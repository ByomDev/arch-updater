"""Downgrade a versiones anteriores presentes en la caché local.

La aplicación no descarga paquetes antiguos: reutiliza los que pacman y yay
conservan en sus cachés. Solo se ofrecen versiones estrictamente anteriores a
la instalada, comparadas con ``vercmp``.
"""

from __future__ import annotations

import os
import platform
import re
import time
from dataclasses import dataclass, field
from functools import cmp_to_key
from pathlib import Path
from stat import S_ISREG

from ..version import vercmp
from .util import run

PACMAN_CACHE_DIR = Path("/var/cache/pacman/pkg")
PACKAGE_SUFFIX = ".pkg.tar.zst"

_PACKAGE_RE = re.compile(
    r"^(?P<name>.+)-(?P<version>[^-]+)-(?P<release>[^-]+)-(?P<arch>[^-]+)"
    r"\.pkg\.tar\.zst$"
)


@dataclass(frozen=True)
class CachedPackage:
    """Un paquete concreto encontrado en la caché."""

    name: str
    version: str  # incluye pkgrel; puede incluir epoch
    arch: str
    path: Path
    source: str  # "pacman" | "yay" | "paru"
    size: int = 0
    mtime: float = 0.0

    @property
    def size_human(self) -> str:
        if not self.size:
            return ""
        value = float(self.size)
        for unit in ("B", "KiB", "MiB", "GiB"):
            if value < 1024 or unit == "GiB":
                return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
            value /= 1024
        return ""

    @property
    def date_human(self) -> str:
        if not self.mtime:
            return ""
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(self.mtime))


@dataclass
class DowngradeCandidate:
    """Un paquete instalado con una o más versiones anteriores en caché."""

    name: str
    installed: str
    versions: list[CachedPackage] = field(default_factory=list)


@dataclass
class DowngradeReport:
    """Resultado de una búsqueda en la caché."""

    candidates: list[DowngradeCandidate] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    cache_files: int = 0
    generated_at: float = field(default_factory=time.time)

    @property
    def total(self) -> int:
        return len(self.candidates)

    @property
    def version_count(self) -> int:
        return sum(len(candidate.versions) for candidate in self.candidates)


def yay_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "yay"


def paru_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "paru" / "clone"


def default_cache_locations() -> list[tuple[Path, str]]:
    """Devuelve las carpetas de caché y su origen.

    En yay y paru los paquetes viven en subcarpetas por paquete; se incluye
    también la raíz por si hay paquetes sueltos.
    """
    locations: list[tuple[Path, str]] = [(PACMAN_CACHE_DIR, "pacman")]
    for root, source in (
        (yay_cache_dir(), "yay"),
        (paru_cache_dir(), "paru"),
    ):
        locations.append((root, source))
        try:
            for entry in sorted(root.iterdir()):
                if entry.is_dir():
                    locations.append((entry, source))
        except OSError:
            pass
    return locations


def parse_package_file(path: Path, source: str) -> CachedPackage | None:
    """Interpreta ``nombre-version-release-arch.pkg.tar.zst``.

    Los nombres de paquete pueden contener guiones; pkgver y pkgrel no. Por eso
    se separa desde la derecha. Las firmas (``.sig``) y los paquetes de
    depuración (``-debug-``) se descartan.
    """
    filename = path.name
    if not filename.endswith(PACKAGE_SUFFIX):
        return None
    if "-debug-" in filename:
        return None

    match = _PACKAGE_RE.match(filename)
    if not match:
        return None
    name = match.group("name")
    if name.endswith("-debug"):
        return None

    try:
        stat = path.stat()
    except OSError:
        return None
    if not S_ISREG(stat.st_mode):
        return None
    return CachedPackage(
        name=name,
        version=f"{match.group('version')}-{match.group('release')}",
        arch=match.group("arch"),
        path=path,
        source=source,
        size=stat.st_size,
        mtime=stat.st_mtime,
    )


def scan_cache(
    locations: list[tuple[Path, str]] | None = None,
) -> tuple[list[CachedPackage], list[str]]:
    """Busca paquetes en las cachés indicadas, sin recorrer subcarpetas."""
    packages: list[CachedPackage] = []
    errors: list[str] = []
    seen: set[tuple[str, str, str]] = set()

    for base, source in (
        locations if locations is not None else default_cache_locations()
    ):
        try:
            entries = list(base.iterdir())
        except FileNotFoundError:
            continue
        except OSError as exc:
            errors.append(f"No se pudo leer {base}: {exc}")
            continue

        for entry in entries:
            package = parse_package_file(entry, source)
            if package is None:
                continue
            key = (package.name, package.version, package.arch)
            if key in seen:
                # Si la misma versión está en pacman y en yay, se conserva la
                # primera (pacman se consulta antes).
                continue
            seen.add(key)
            packages.append(package)

    return packages, errors


def parse_installed(text: str) -> dict[str, str]:
    """Convierte la salida de ``pacman -Q`` en ``{nombre: versión}``."""
    installed: dict[str, str] = {}
    for raw in text.splitlines():
        parts = raw.strip().split(None, 1)
        if len(parts) == 2:
            installed[parts[0]] = parts[1].strip()
    return installed


def installed_packages() -> tuple[dict[str, str], list[str]]:
    proc = run(["pacman", "-Q"], timeout=120)
    if not proc.ok:
        detail = (proc.stderr or proc.stdout).strip()
        return {}, ["pacman -Q falló" + (f": {detail.splitlines()[-1]}" if detail else "")]
    return parse_installed(proc.stdout), []


def _arch_rank(package: CachedPackage) -> int:
    machine = platform.machine()
    return 0 if package.arch in {machine, "any"} else 1


def _dedupe_versions(packages: list[CachedPackage]) -> list[CachedPackage]:
    by_version: dict[str, CachedPackage] = {}
    for package in packages:
        previous = by_version.get(package.version)
        if previous is None or _arch_rank(package) < _arch_rank(previous):
            by_version[package.version] = package
    return list(by_version.values())


def _compare_newest_first(left: CachedPackage, right: CachedPackage) -> int:
    result = vercmp(left.version, right.version)
    if result:
        return -result
    return (_arch_rank(left) > _arch_rank(right)) - (
        _arch_rank(left) < _arch_rank(right)
    )


def collect_downgrades(
    locations: list[tuple[Path, str]] | None = None,
    installed: dict[str, str] | None = None,
) -> DowngradeReport:
    """Busca paquetes instalados con alguna versión anterior en la caché.

    ``installed`` permite inyectar ``pacman -Q`` en los tests. Nunca lanza:
    acumula los avisos en ``report.errors``.
    """
    report = DowngradeReport(generated_at=time.time())
    if installed is None:
        installed, errors = installed_packages()
        report.errors.extend(errors)

    packages, errors = scan_cache(locations)
    report.cache_files = len(packages)
    report.errors.extend(errors)

    grouped: dict[str, list[CachedPackage]] = {}
    for package in packages:
        current = installed.get(package.name)
        if current is None:
            continue
        if vercmp(package.version, current) < 0:
            grouped.setdefault(package.name, []).append(package)

    for name in sorted(grouped):
        versions = _dedupe_versions(grouped[name])
        versions.sort(key=cmp_to_key(_compare_newest_first))
        report.candidates.append(
            DowngradeCandidate(
                name=name,
                installed=installed[name],
                versions=versions,
            )
        )

    return report


def build_downgrade_command(package: CachedPackage) -> list[str]:
    """Orden exacta que se ejecutará en el terminal embebido."""
    return ["pacman", "-U", str(package.path)]
