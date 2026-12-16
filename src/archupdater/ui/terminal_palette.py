"""Paleta del terminal embebido, tomada de la configuración de kitty.

El objetivo es que el terminal de la aplicación se vea como el terminal real
del escritorio: mismos colores ANSI, mismo fondo, cursor, selección y fuente.
Si no existe ``kitty.conf`` se usa la paleta One Dark histórica de la app.
"""

from __future__ import annotations

import glob
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtGui import QColor

# pyte usa estos nombres para los 16 colores ANSI. ``brown`` y ``yellow``
# comparten el mismo índice (3), igual que sus variantes brillantes.
_ANSI_BY_INDEX: tuple[tuple[str, ...], ...] = (
    ("black",),
    ("red",),
    ("green",),
    ("brown", "yellow"),
    ("blue",),
    ("magenta",),
    ("cyan",),
    ("white",),
    ("brightblack",),
    ("brightred",),
    ("brightgreen",),
    ("brightbrown", "brightyellow"),
    ("brightblue",),
    ("brightmagenta",),
    ("brightcyan",),
    ("brightwhite",),
)

DEFAULT_ANSI = {
    "black": "#282c34",
    "red": "#e06c75",
    "green": "#98c379",
    "brown": "#e5c07b",
    "yellow": "#e5c07b",
    "blue": "#61afef",
    "magenta": "#c678dd",
    "cyan": "#56b6c2",
    "white": "#dcdfe4",
    "brightblack": "#5c6370",
    "brightred": "#ff6b6b",
    "brightgreen": "#a5e075",
    "brightbrown": "#ffd580",
    "brightyellow": "#ffd580",
    "brightblue": "#7cb7ff",
    "brightmagenta": "#e39ff6",
    "brightcyan": "#6fd7e1",
    "brightwhite": "#ffffff",
}

DEFAULT_FG = "#d7dae0"
DEFAULT_BG = "#1e2227"

_RGBA_RE = re.compile(
    r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*[\d.]+)?\s*\)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TerminalPalette:
    """Colores y tipografía que usa ``EmbeddedTerminal``."""

    foreground: str = DEFAULT_FG
    background: str = DEFAULT_BG
    cursor: str = DEFAULT_FG
    cursor_text: str = DEFAULT_BG
    selection_background: str = "#3e4451"
    selection_foreground: str = "#ffffff"
    ansi: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_ANSI))
    font_family: str = "JetBrainsMono Nerd Font Mono"
    font_size: float = 10.0
    padding: int = 6
    opacity: float = 1.0
    source: str = "default"

    @property
    def border(self) -> str:
        """Color de borde que integra el terminal en la tarjeta."""
        return self.ansi.get("black", self.background)


def _config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))


def kitty_config_path() -> Path | None:
    """Localiza ``kitty.conf`` respetando las variables de kitty y XDG."""
    explicit = os.environ.get("ARCH_UPDATER_KITTY_CONF")
    if explicit:
        path = Path(explicit).expanduser()
        return path if path.is_file() else None

    kitty_dir = os.environ.get("KITTY_CONFIG_DIRECTORY")
    if kitty_dir:
        path = Path(kitty_dir).expanduser() / "kitty.conf"
        if path.is_file():
            return path

    path = _config_home() / "kitty" / "kitty.conf"
    return path if path.is_file() else None


def normalize_color(value: str | None) -> str | None:
    """Normaliza un color de kitty/Quickshell/AGS a ``#rrggbb``."""
    if not value:
        return None
    value = value.strip().strip("\"'")
    if not value or value.lower() in {"none", "transparent"}:
        return None

    match = _RGBA_RE.fullmatch(value)
    if match:
        red, green, blue = (max(0, min(255, int(part))) for part in match.groups())
        return QColor(red, green, blue).name()

    color = QColor(value)
    if not color.isValid():
        return None
    return color.name()


def _iter_config(path: Path, seen: set[Path] | None = None):
    """Recorre kitty.conf y sus ``include``/``globinclude`` en orden."""
    if seen is None:
        seen = set()
    try:
        resolved = path.expanduser().resolve()
    except OSError:
        return
    if resolved in seen or not resolved.is_file():
        return
    seen.add(resolved)

    try:
        lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return

    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        key, value = parts[0].lower(), parts[1].strip()
        # Comentario en línea: «foreground #fff # comentario».
        if " #" in value:
            value = value.split(" #", 1)[0].strip()

        if key in {"include", "globinclude"}:
            pattern = os.path.expandvars(os.path.expanduser(value.strip("\"'")))
            if not os.path.isabs(pattern):
                pattern = str(resolved.parent / pattern)
            for match in sorted(glob.glob(pattern)):
                yield from _iter_config(Path(match), seen)
            continue

        yield key, value


def load_terminal_palette(path: Path | None = None) -> TerminalPalette:
    """Carga la paleta de kitty; si no hay configuración, usa One Dark."""
    config = path or kitty_config_path()
    if config is None:
        return TerminalPalette()

    values: dict[str, str] = {}
    for key, value in _iter_config(config):
        values[key] = value

    if not values:
        return TerminalPalette()

    ansi = dict(DEFAULT_ANSI)
    for index, names in enumerate(_ANSI_BY_INDEX):
        color = normalize_color(values.get(f"color{index}"))
        if color:
            for name in names:
                ansi[name] = color

    foreground = normalize_color(values.get("foreground")) or DEFAULT_FG
    background = normalize_color(values.get("background")) or DEFAULT_BG
    cursor = normalize_color(values.get("cursor")) or foreground
    cursor_text = normalize_color(values.get("cursor_text_color")) or background
    selection_background = (
        normalize_color(values.get("selection_background")) or ansi["cyan"]
    )
    selection_foreground = (
        normalize_color(values.get("selection_foreground")) or background
    )

    font_family = (
        values.get("font_family", "").strip().strip("\"'")
        or "JetBrainsMono Nerd Font Mono"
    )
    try:
        font_size = float(values.get("font_size", "10").split()[0])
    except (ValueError, IndexError):
        font_size = 10.0
    try:
        padding = int(float(values.get("window_padding_width", "6").split()[0]))
    except (ValueError, IndexError):
        padding = 6
    try:
        opacity = float(values.get("background_opacity", "1").split()[0])
    except (ValueError, IndexError):
        opacity = 1.0

    return TerminalPalette(
        foreground=foreground,
        background=background,
        cursor=cursor,
        cursor_text=cursor_text,
        selection_background=selection_background,
        selection_foreground=selection_foreground,
        ansi=ansi,
        font_family=font_family,
        font_size=max(8.0, min(18.0, font_size)),
        padding=max(0, min(20, padding)),
        opacity=max(0.2, min(1.0, opacity)),
        source=str(config),
    )
