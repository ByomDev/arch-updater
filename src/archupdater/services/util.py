"""Utilidades para ejecutar comandos del sistema."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass


# Forzamos locale C para que la salida de pacman/yay sea parseable.
_COMMAND_ENV = {**os.environ, "LC_ALL": "C", "LANG": "C"}


@dataclass
class CommandResult:
    cmd: list[str]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def run(cmd: list[str], timeout: float = 60.0) -> CommandResult:
    """Ejecuta un comando sin shell y captura su salida."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            env=_COMMAND_ENV,
            timeout=timeout,
            check=False,
        )
        return CommandResult(cmd, proc.returncode, proc.stdout, proc.stderr)
    except subprocess.TimeoutExpired as exc:
        return CommandResult(
            cmd,
            124,
            (exc.stdout or b"").decode("utf-8", "replace")
            if isinstance(exc.stdout, bytes)
            else (exc.stdout or ""),
            f"Tiempo de espera agotado tras {timeout:.0f}s",
        )
    except OSError as exc:
        return CommandResult(cmd, 127, "", str(exc))


def which(name: str) -> str | None:
    return shutil.which(name)


def have(name: str) -> bool:
    return shutil.which(name) is not None
