"""Punto de entrada del backend: reúne repos oficiales y AUR."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from ..models import UpdateItem
from .aur import get_aur_updates
from .repo import get_repo_updates
from .upgrade import detect_aur_helper
from .util import have


@dataclass
class Report:
    items: list[UpdateItem] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    generated_at: float = field(default_factory=time.time)
    tools: dict = field(default_factory=dict)
    fatal: bool = False

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def repo_count(self) -> int:
        return sum(1 for item in self.items if item.kind == "repo")

    @property
    def aur_count(self) -> int:
        return sum(1 for item in self.items if item.kind == "aur")

    @property
    def held_count(self) -> int:
        return sum(1 for item in self.items if item.held)


def collect_updates(holds: set[str] | frozenset[str] = frozenset()) -> Report:
    """Consulta repos oficiales y AUR. Nunca lanza: acumula errores."""
    report = Report(
        generated_at=time.time(),
        tools={
            "pacman": have("pacman"),
            "checkupdates": have("checkupdates"),
            "vercmp": have("vercmp"),
            "yay": have("yay"),
            "paru": have("paru"),
            "aur_helper": detect_aur_helper(),
        },
    )
    report.fatal = not report.tools.get("pacman", False)

    with ThreadPoolExecutor(max_workers=2) as pool:
        repo_future = pool.submit(get_repo_updates, holds)
        aur_future = pool.submit(get_aur_updates, holds)

        try:
            repo_items, repo_errors = repo_future.result()
            report.items.extend(repo_items)
            report.errors.extend(repo_errors)
        except Exception as exc:  # pragma: no cover - salvaguarda
            report.errors.append(f"Error consultando repos oficiales: {exc}")

        try:
            aur_items, aur_errors = aur_future.result()
            report.items.extend(aur_items)
            report.errors.extend(aur_errors)
        except Exception as exc:  # pragma: no cover - salvaguarda
            report.errors.append(f"Error consultando el AUR: {exc}")

    report.items.sort(key=lambda item: (0 if item.kind == "repo" else 1, item.name.lower()))
    return report
