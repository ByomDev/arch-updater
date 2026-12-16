"""Actualizaciones de paquetes del Arch User Repository."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from ..models import UpdateItem
from ..version import vercmp
from .util import have, run

AUR_RPC = "https://aur.archlinux.org/rpc/v5/info"
AUR_PACKAGE_URL = "https://aur.archlinux.org/packages/{name}"
USER_AGENT = "arch-updater/0.1 (+https://github.com/ByomDev/arch-updater)"
CHUNK_SIZE = 100


def get_foreign_packages() -> dict[str, str]:
    """Paquetes instalados que no están en ningún repo (normalmente AUR)."""
    if not have("pacman"):
        return {}
    proc = run(["pacman", "-Qm"], timeout=60)
    if proc.returncode not in (0, 1):
        return {}
    packages: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            packages[parts[0]] = parts[1]
    return packages


def fetch_aur_info(names: list[str]) -> dict[str, dict]:
    """Consulta la API oficial del AUR en lotes."""
    result: dict[str, dict] = {}
    for start in range(0, len(names), CHUNK_SIZE):
        chunk = names[start : start + CHUNK_SIZE]
        query = urllib.parse.urlencode([("arg[]", name) for name in chunk])
        request = urllib.request.Request(
            f"{AUR_RPC}?{query}",
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.load(response)
        for package in payload.get("results", []):
            name = package.get("Name")
            if name:
                result[name] = package
    return result


def get_aur_updates(held: set[str] | frozenset[str] = frozenset()) -> tuple[list[UpdateItem], list[str]]:
    """Devuelve las actualizaciones de AUR y una lista de avisos."""
    foreign = get_foreign_packages()
    if not foreign:
        return [], []

    try:
        info = fetch_aur_info(sorted(foreign))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return [], [f"No se pudo consultar el AUR: {exc}"]

    items: list[UpdateItem] = []
    for name, installed in foreign.items():
        package = info.get(name)
        if not package:
            # Paquete local que no está publicado en el AUR (o fue eliminado).
            continue
        remote = package.get("Version")
        if not remote:
            continue
        try:
            if vercmp(remote, installed) <= 0:
                continue
        except Exception:
            continue

        items.append(
            UpdateItem(
                name=name,
                kind="aur",
                repo="aur",
                current=installed,
                new=remote,
                url=AUR_PACKAGE_URL.format(name=name),
                description=package.get("Description") or "",
                arch="any",
                held=name in held,
                votes=package.get("NumVotes"),
                popularity=package.get("Popularity"),
                out_of_date=bool(package.get("OutOfDate")),
                extra={
                    "aur_id": package.get("ID"),
                    "maintainer": package.get("Maintainer"),
                    "last_modified": package.get("LastModified"),
                },
            )
        )

    return items, []
