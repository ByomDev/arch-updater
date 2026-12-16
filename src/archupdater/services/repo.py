"""Actualizaciones de los repositorios oficiales."""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

from ..models import UpdateItem
from .sync_db import RepoPackage, load_sync_packages, package_page_url
from .util import have, run

_UPGRADE_LINE = re.compile(r"^(\S+)\s+(\S+)\s+->\s+(\S+)$")


def _wait_for_checkupdates_lock(timeout: float = 45.0) -> None:
    """Si otra instancia de checkupdates (p. ej. Quickshell) tiene db.lck, espera."""
    tmp_base = os.environ.get("CHECKUPDATES_DB") or (
        f"{os.environ.get('TMPDIR') or '/tmp'}/checkup-db-{os.getuid()}"
    )
    lock_file = Path(tmp_base) / "db.lck"
    deadline = time.monotonic() + timeout
    while lock_file.exists() and time.monotonic() < deadline:
        time.sleep(0.25)


def parse_upgrade_lines(text: str):
    """Extrae ``(nombre, versión_actual, versión_nueva)`` de checkupdates/-Qu."""
    for raw in text.splitlines():
        match = _UPGRADE_LINE.match(raw.strip())
        if match:
            yield match.group(1), match.group(2), match.group(3)


def get_repo_updates(held: set[str] | frozenset[str] = frozenset()) -> tuple[list[UpdateItem], list[str]]:
    """Devuelve las actualizaciones de repos oficiales y una lista de avisos."""
    errors: list[str] = []

    if have("checkupdates"):
        _wait_for_checkupdates_lock()
        proc = run(["checkupdates"], timeout=180)
        # checkupdates devuelve 2 cuando no hay actualizaciones.
        if proc.returncode not in (0, 2):
            detail = (proc.stderr or proc.stdout).strip()
            errors.append(
                "checkupdates falló"
                + (f": {detail.splitlines()[-1]}" if detail else "")
            )
        output = proc.stdout
        tool = "checkupdates"
    elif have("pacman"):
        proc = run(["pacman", "-Qu"], timeout=120)
        if proc.returncode not in (0, 1):
            detail = (proc.stderr or proc.stdout).strip()
            errors.append(
                "pacman -Qu falló"
                + (f": {detail.splitlines()[-1]}" if detail else "")
            )
        output = proc.stdout
        tool = "pacman -Qu"
        errors.append(
            "checkupdates no está instalado (pacman-contrib); se usa 'pacman -Qu', "
            "que puede trabajar con una base de datos desactualizada."
        )
    else:
        return [], ["No se encontró pacman en el sistema."]

    upgrades = list(parse_upgrade_lines(output))
    if not upgrades:
        return [], errors

    names = {name for name, _, _ in upgrades}
    try:
        packages: dict[str, RepoPackage] = load_sync_packages(only=names)
    except TypeError:
        packages = load_sync_packages()
    items: list[UpdateItem] = []

    for name, current, new in upgrades:
        meta = packages.get(name)
        repo = meta.repo if meta else "?"
        arch = meta.arch if meta else ""
        items.append(
            UpdateItem(
                name=name,
                kind="repo",
                repo=repo,
                current=current,
                new=new,
                url=package_page_url(repo, arch, name),
                description=meta.description if meta else "",
                arch=arch,
                size=meta.csize if meta else 0,
                held=name in held,
                extra={"tool": tool},
            )
        )

    return items, errors
