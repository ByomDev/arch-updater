"""Lectura de las bases de datos de sincronización de pacman.

Los ficheros ``/var/lib/pacman/sync/*.db`` son tar.gz con un fichero ``desc``
por paquete. Leerlos es rápido, no requiere root y no bloquea pacman.
"""

from __future__ import annotations

import os
import tarfile
from dataclasses import dataclass
from pathlib import Path

DEFAULT_SYNC_DIR = Path("/var/lib/pacman/sync")


def _active_sync_dir(db_dir: Path | str) -> Path:
    directory = Path(db_dir)
    if directory != DEFAULT_SYNC_DIR:
        return directory
    tmp_base = os.environ.get("CHECKUPDATES_DB") or (
        f"{os.environ.get('TMPDIR') or '/tmp'}/checkup-db-{os.getuid()}"
    )
    checkup_sync = Path(tmp_base) / "sync"
    if checkup_sync.is_dir() and any(checkup_sync.glob("*.db")):
        return checkup_sync
    return directory


def _member_pkg_name(member_name: str) -> str:
    """Extrae el nombre del paquete desde ``<nombre>-<ver>-<rel>/desc``."""
    folder = member_name.split("/", 1)[0]
    parts = folder.rsplit("-", 2)
    return parts[0] if len(parts) == 3 else folder


@dataclass(frozen=True)
class RepoPackage:
    name: str
    version: str
    repo: str
    description: str = ""
    url: str = ""
    arch: str = ""
    csize: int = 0


def _first(value):
    if isinstance(value, list):
        return value[0] if value else ""
    return value or ""


def parse_desc(text: str) -> dict[str, list[str]]:
    """Convierte el contenido de un fichero ``desc`` en un diccionario."""
    fields: dict[str, list[str]] = {}
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            current = None
            continue
        if line.startswith("%") and line.endswith("%") and len(line) > 2:
            current = line.strip("%")
            fields.setdefault(current, [])
        elif current is not None:
            fields[current].append(line)
    return fields


def _to_int(value: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def load_sync_packages(
    db_dir: Path | str = DEFAULT_SYNC_DIR,
    only: set[str] | frozenset[str] | None = None,
) -> dict[str, RepoPackage]:
    """Devuelve ``{nombre: RepoPackage}`` con los paquetes de los repos."""
    if only is not None and not only:
        return {}
    directory = _active_sync_dir(db_dir)
    if not directory.is_dir():
        return {}

    result: dict[str, RepoPackage] = {}
    databases = sorted(
        directory.glob("*.db"),
        # Los repos *-testing se procesan al final y solo rellenan huecos.
        key=lambda path: path.stem.endswith("-testing"),
    )

    for database in databases:
        repo = database.stem
        is_testing = repo.endswith("-testing")
        try:
            with tarfile.open(database, "r:*") as archive:
                for member in archive:
                    if not member.isfile() or not member.name.endswith("/desc"):
                        continue
                    if only is not None and _member_pkg_name(member.name) not in only:
                        continue
                    handle = archive.extractfile(member)
                    if handle is None:
                        continue
                    fields = parse_desc(handle.read().decode("utf-8", "replace"))
                    name = _first(fields.get("NAME"))
                    version = _first(fields.get("VERSION"))
                    if not name or not version:
                        continue
                    if only is not None and name not in only:
                        continue
                    if is_testing and name in result:
                        continue
                    result[name] = RepoPackage(
                        name=name,
                        version=version,
                        repo=repo,
                        description=_first(fields.get("DESC")),
                        url=_first(fields.get("URL")),
                        arch=_first(fields.get("ARCH")),
                        csize=_to_int(_first(fields.get("CSIZE"))),
                    )
                    if only is not None and not is_testing and len(result) >= len(only):
                        break
        except (tarfile.TarError, OSError):
            continue
        if only is not None and not is_testing and len(result) >= len(only):
            break

    return result


def package_page_url(repo: str, arch: str, name: str) -> str:
    """URL de la página oficial del paquete."""
    if not repo or repo in {"?", "aur"}:
        return f"https://archlinux.org/packages/?q={name}"
    arch = arch or "x86_64"
    return f"https://archlinux.org/packages/{repo}/{arch}/{name}/"
