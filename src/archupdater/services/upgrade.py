"""Construcción y lanzamiento de las órdenes de actualización.

Regla de oro de Arch: los repos oficiales se actualizan siempre con una
actualización completa (``pacman -Syu``). Los paquetes en espera se excluyen
con ``--ignore``. Nunca se hace un *partial upgrade*.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import time
import uuid
from pathlib import Path

from .util import have

AUR_HELPERS = ("yay", "paru", "pikaur")


def detect_aur_helper() -> str | None:
    for helper in AUR_HELPERS:
        if have(helper):
            return helper
    return None


def build_repo_command(holds: set[str] | frozenset[str] = frozenset()) -> list[str]:
    command = ["pacman", "-Syu"]
    if holds:
        command.append("--ignore=" + ",".join(sorted(holds)))
    return command


def build_aur_command(
    holds: set[str] | frozenset[str] = frozenset(),
    helper: str | None = None,
) -> list[str] | None:
    helper = helper or detect_aur_helper()
    if not helper:
        return None
    command = [helper, "-Sua"]
    if holds:
        command.append("--ignore=" + ",".join(sorted(holds)))
    return command


def preview(command: list[str], needs_sudo: bool = False) -> str:
    return ("sudo " if needs_sudo else "") + shlex.join(command)


def run_interactive(command: list[str], needs_sudo: bool = False) -> int:
    """Ejecuta en la terminal actual, mostrando la salida en vivo."""
    full = (["sudo"] if needs_sudo else []) + command
    try:
        return subprocess.call(full)
    except OSError as exc:
        print(f"No se pudo ejecutar {shlex.join(full)}: {exc}")
        return 127


def _cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    path = Path(base) / "arch-updater" if base else Path.home() / ".cache" / "arch-updater"
    path.mkdir(parents=True, exist_ok=True)
    return path


def prepare_marker() -> Path:
    """Crea una ruta de marcador única y limpia para vigilar el fin del proceso.

    Se usa desde el terminal embebido: la orden termina con
    ``echo $? > marcador``, así la GUI sabe cuándo ha terminado sin analizar
    la salida del terminal.
    """
    marker = _cache_dir() / f"upgrade-{int(time.time())}-{os.getpid()}-{uuid.uuid4().hex[:6]}.rc"
    marker.unlink(missing_ok=True)
    return marker


_TERMINALS = (
    ("foot", lambda script: ["foot", "-e", script]),
    ("alacritty", lambda script: ["alacritty", "-e", script]),
    ("kitty", lambda script: ["kitty", script]),
    ("wezterm", lambda script: ["wezterm", "start", "--", script]),
    ("konsole", lambda script: ["konsole", "-e", script]),
    ("gnome-terminal", lambda script: ["gnome-terminal", "--", script]),
    ("xterm", lambda script: ["xterm", "-e", script]),
)


def detect_terminal():
    for name, builder in _TERMINALS:
        if have(name):
            return name, builder
    return None, None


def _write_wrapper(command: list[str], needs_sudo: bool, marker: Path) -> Path:
    line = preview(command, needs_sudo)
    script = _cache_dir() / f"upgrade-{int(time.time())}-{os.getpid()}.sh"
    content = f"""#!/bin/sh
# Generado por arch-updater. Puedes borrarlo sin problema.
{line}
rc=$?
echo
if [ "$rc" -eq 0 ]; then
    echo "✔ Proceso completado correctamente."
else
    echo "✘ El proceso terminó con código $rc."
fi
echo "$rc" > {shlex.quote(str(marker))}
printf '\\nPulsa Enter para cerrar…'
read _ || true
"""
    script.write_text(content, encoding="utf-8")
    script.chmod(0o755)
    return script


def launch_in_terminal(
    command: list[str],
    needs_sudo: bool = False,
) -> tuple[Path, Path]:
    """Abre una terminal con el comando y devuelve ``(marcador, script)``.

    El marcador contiene el código de salida cuando el proceso termina; la GUI
    lo vigila para refrescar automáticamente.
    """
    name, builder = detect_terminal()
    if not builder:
        raise RuntimeError(
            "No se encontró ninguna terminal gráfica (foot, alacritty, kitty, "
            "wezterm, konsole, gnome-terminal o xterm)."
        )

    marker = _cache_dir() / f"upgrade-{int(time.time())}-{os.getpid()}.rc"
    marker.unlink(missing_ok=True)
    script = _write_wrapper(command, needs_sudo, marker)

    try:
        subprocess.Popen(
            builder(str(script)),
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    except OSError as exc:
        raise RuntimeError(f"No se pudo abrir {name}: {exc}") from exc

    return marker, script
