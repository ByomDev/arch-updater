"""Paquetes en espera ("holds") persistidos en JSON.

Un hold significa: no actualices este paquete hasta que lo libere. Se traduce
en el flag ``--ignore`` al ejecutar la actualización completa.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

APP_DIR = "arch-updater"


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    return Path(base) / APP_DIR if base else Path.home() / ".config" / APP_DIR


class HoldsStore:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else config_dir() / "holds.json"

    def load(self) -> set[str]:
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return set()
        if isinstance(data, dict):
            values = data.get("holds", [])
        elif isinstance(data, list):
            values = data
        else:
            values = []
        return {str(value) for value in values if str(value).strip()}

    def save(self, holds: set[str] | frozenset[str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "holds": sorted(holds)}
        # Escritura atómica para no corromper el fichero si se interrumpe.
        handle = tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=self.path.parent,
            prefix=".holds-",
            suffix=".tmp",
            delete=False,
        )
        try:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        finally:
            handle.close()
        os.replace(handle.name, self.path)

    def add(self, name: str) -> None:
        holds = self.load()
        holds.add(name)
        self.save(holds)

    def remove(self, name: str) -> None:
        holds = self.load()
        holds.discard(name)
        self.save(holds)

    def toggle(self, name: str) -> bool:
        holds = self.load()
        if name in holds:
            holds.discard(name)
            result = False
        else:
            holds.add(name)
            result = True
        self.save(holds)
        return result
