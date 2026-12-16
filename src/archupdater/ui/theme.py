"""Temas y hoja de estilos de la interfaz.

La app lee los colores generados por Matugen para Quickshell
(``~/.config/quickshell/config/colors.json``) y, si no existen, busca la
configuración antigua de AGS o usa el esquema claro/oscuro del sistema.
La variable de entorno ``ARCH_UPDATER_THEME`` permite forzar ``dark`` o ``light``.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from string import Template

from PySide6.QtCore import QFileSystemWatcher, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette

from .terminal_palette import normalize_color


@dataclass(frozen=True)
class Theme:
    name: str
    bg: str
    surface: str
    surface_alt: str
    surface_hover: str
    border: str
    border_strong: str
    text: str
    muted: str
    faint: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_text: str
    on_accent: str
    warning: str
    warning_bg: str
    warning_border: str
    success: str
    danger: str
    terminal_bg: str

    def alpha(self, color: str, value: float) -> str:
        """Devuelve un color CSS con transparencia."""
        c = QColor(color)
        return f"rgba({c.red()}, {c.green()}, {c.blue()}, {value:.3f})"

    def color(self, value: str, alpha: float = 1.0) -> QColor:
        """Devuelve un QColor listo para pintar con QPainter."""
        c = QColor(value)
        c.setAlphaF(max(0.0, min(1.0, alpha)))
        return c

    @property
    def accent_soft(self) -> str:
        return self.alpha(self.accent, 0.16 if self.name == "dark" else 0.10)

    @property
    def accent_soft_hover(self) -> str:
        return self.alpha(self.accent, 0.24 if self.name == "dark" else 0.16)

    @property
    def accent_border(self) -> str:
        return self.alpha(self.accent, 0.40 if self.name == "dark" else 0.30)

    @property
    def selection(self) -> str:
        return self.alpha(self.accent, 0.18 if self.name == "dark" else 0.12)

    @property
    def warning_soft(self) -> str:
        return self.alpha(self.warning, 0.14 if self.name == "dark" else 0.10)

    @property
    def warning_soft_hover(self) -> str:
        return self.alpha(self.warning, 0.22 if self.name == "dark" else 0.16)

    @property
    def warning_border_soft(self) -> str:
        return self.alpha(self.warning, 0.40 if self.name == "dark" else 0.30)


DARK = Theme(
    name="dark",
    bg="#0c0f15",
    surface="#131821",
    surface_alt="#181e29",
    surface_hover="#202836",
    border="#242c3a",
    border_strong="#323d50",
    text="#e8ecf4",
    muted="#8b95a9",
    faint="#5c6678",
    accent="#1f9bdd",
    accent_hover="#35aef0",
    accent_pressed="#1583bd",
    accent_text="#6cc6f5",
    on_accent="#ffffff",
    warning="#e6b450",
    warning_bg="#241f14",
    warning_border="#4a3d1c",
    success="#7ed491",
    danger="#f07178",
    terminal_bg="#0b0e14",
)

LIGHT = Theme(
    name="light",
    bg="#f2f5f9",
    surface="#ffffff",
    surface_alt="#f7f9fc",
    surface_hover="#eef3f9",
    border="#e2e8f0",
    border_strong="#cfd8e3",
    text="#1a2332",
    muted="#647083",
    faint="#98a3b3",
    accent="#0f86c9",
    accent_hover="#0a74b2",
    accent_pressed="#08608f",
    accent_text="#0b74b0",
    on_accent="#ffffff",
    warning="#a86a00",
    warning_bg="#fff8e8",
    warning_border="#f0d79a",
    success="#2f9e5f",
    danger="#d64550",
    terminal_bg="#0b0e14",
)


_QUICKSHELL_FILES = (
    "config/colors.json",
    "colors.json",
)

_AGS_FILES = (
    "style/abstracts/_variables.scss",
    "style/abstracts/_colors.scss",
    "style/_variables.scss",
    "style/colors.scss",
    "_variables.scss",
    "colors.scss",
)

_SCSS_VAR_RE = re.compile(r"^\s*\$([A-Za-z0-9_-]+)\s*:\s*([^;]+);", re.MULTILINE)
_CAMEL_SPLIT_RE = re.compile(r"([a-z0-9])([A-Z])")
_TRUTHY_ENV = {"1", "true", "yes"}


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _TRUTHY_ENV


def _config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))


def _normalize_token_key(name: str) -> str:
    return _CAMEL_SPLIT_RE.sub(r"\1_\2", name).replace("-", "_").lower()


def quickshell_config_path() -> Path | None:
    """Localiza el archivo JSON de colores generado por Matugen para Quickshell."""
    explicit = os.environ.get("ARCH_UPDATER_QUICKSHELL_CONFIG")
    if explicit:
        path = Path(explicit).expanduser()
        return path if path.is_file() else None

    root = _config_home() / "quickshell"
    for relative in _QUICKSHELL_FILES:
        path = root / relative
        if path.is_file():
            return path
    return None


def ags_config_path() -> Path | None:
    """Localiza el archivo de colores generado por Matugen para AGS (respaldo)."""
    explicit = os.environ.get("ARCH_UPDATER_AGS_CONFIG")
    if explicit:
        path = Path(explicit).expanduser()
        return path if path.is_file() else None

    root = _config_home() / "ags"
    for relative in _AGS_FILES:
        path = root / relative
        if path.is_file():
            return path
    return None


def _read_json_tokens(path: Path) -> dict[str, str | bool]:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    tokens: dict[str, str | bool] = {}
    for key, value in data.items():
        if not isinstance(key, str):
            continue
        norm = _normalize_token_key(key)
        if isinstance(value, bool):
            tokens[norm] = value
        elif isinstance(value, str):
            tokens[norm] = value.strip()
    return tokens


def _read_scss_variables(path: Path) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//[^\n]*", "", text)
    return {
        name: value.strip()
        for name, value in _SCSS_VAR_RE.findall(text)
    }


def _resolve_scss(name: str, variables: dict[str, str], depth: int = 0) -> str | None:
    if depth > 8:
        return None
    value = variables.get(name)
    if value is None:
        return None
    value = value.strip()
    if value.startswith("$"):
        return _resolve_scss(value[1:].strip(), variables, depth + 1)
    return value


def _token_color(tokens: dict[str, str | bool], *names: str) -> str | None:
    for name in names:
        raw = tokens.get(name)
        if isinstance(raw, str):
            color = normalize_color(raw)
            if color:
                return color
    return None


def _mix_color(first: str, second: str, weight: float) -> str:
    a, b = QColor(first), QColor(second)
    weight = max(0.0, min(1.0, weight))
    return QColor(
        round(a.red() * weight + b.red() * (1.0 - weight)),
        round(a.green() * weight + b.green() * (1.0 - weight)),
        round(a.blue() * weight + b.blue() * (1.0 - weight)),
    ).name()


def _shift_color(color: str, factor: float) -> str:
    value = QColor(color)
    if factor >= 1.0:
        return value.lighter(round(factor * 100)).name()
    return value.darker(round(100.0 / factor)).name()


def _build_theme_from_tokens(tokens: dict[str, str | bool]) -> Theme | None:
    """Construye un ``Theme`` a partir de tokens Material 3 normalizados."""
    if not tokens:
        return None

    background = _token_color(
        tokens, "background", "surface_dim", "surface_container_lowest"
    )
    text = _token_color(tokens, "on_background", "on_surface", "fg")
    if not background or not text:
        return None

    dark_raw = tokens.get("dark_mode")
    if dark_raw is None:
        dark_raw = tokens.get("darkmode")
    if isinstance(dark_raw, bool):
        is_dark = dark_raw
    elif isinstance(dark_raw, str) and dark_raw.strip().lower() in _TRUTHY_ENV:
        is_dark = True
    elif isinstance(dark_raw, str) and dark_raw.strip().lower() in {"false", "0", "no"}:
        is_dark = False
    else:
        is_dark = QColor(background).lightness() < 128

    surface = _token_color(
        tokens, "surface_container", "surface", "surface_container_low"
    ) or _mix_color(background, text, 0.06)
    surface_alt = _token_color(
        tokens, "surface_container_high", "surface_container"
    ) or _mix_color(background, text, 0.10)
    surface_hover = _token_color(
        tokens, "surface_container_highest", "surface_container_high"
    ) or _mix_color(background, text, 0.15)
    border = _token_color(
        tokens, "outline_variant", "outline"
    ) or _mix_color(background, text, 0.18)
    border_strong = _token_color(
        tokens, "outline", "on_surface_variant"
    ) or _mix_color(background, text, 0.30)
    muted = _token_color(
        tokens, "on_surface_variant", "outline"
    ) or _mix_color(background, text, 0.65)
    faint = _token_color(
        tokens, "outline", "on_surface_variant"
    ) or _mix_color(background, text, 0.42)

    accent = _token_color(
        tokens, "primary", "primary_fixed", "accent"
    ) or "#1f9bdd"
    on_accent = _token_color(
        tokens, "on_primary", "on_primary_container"
    ) or background
    if is_dark:
        accent_text = _token_color(
            tokens, "primary", "primary_fixed"
        ) or accent
    else:
        accent_text = _token_color(
            tokens, "on_primary_container", "on_primary"
        ) or accent
    accent_hover = _shift_color(accent, 1.12 if is_dark else 0.88)
    accent_pressed = _shift_color(accent, 0.86 if is_dark else 0.76)

    danger = _token_color(tokens, "error", "red") or "#f07178"
    warning = danger
    warning_bg = _mix_color(
        _token_color(tokens, "error_container", "error") or danger,
        background,
        0.35,
    )
    warning_border = _mix_color(danger, background, 0.55)
    if is_dark:
        success = _token_color(
            tokens, "accent_green", "tertiary", "primary"
        ) or "#7ed491"
    else:
        success = _token_color(
            tokens, "tertiary", "primary"
        ) or "#2f9e5f"
    terminal_bg = _token_color(
        tokens, "surface_container_lowest", "surface_dim", "background"
    ) or background

    return Theme(
        name="dark" if is_dark else "light",
        bg=background,
        surface=surface,
        surface_alt=surface_alt,
        surface_hover=surface_hover,
        border=border,
        border_strong=border_strong,
        text=text,
        muted=muted,
        faint=faint,
        accent=accent,
        accent_hover=accent_hover,
        accent_pressed=accent_pressed,
        accent_text=accent_text,
        on_accent=on_accent,
        warning=warning,
        warning_bg=warning_bg,
        warning_border=warning_border,
        success=success,
        danger=danger,
        terminal_bg=terminal_bg,
    )


def load_quickshell_theme(path: Path | None = None) -> Theme | None:
    """Construye un tema Qt a partir de ``colors.json`` generado por Matugen para Quickshell."""
    config = path or quickshell_config_path()
    if config is None:
        return None
    tokens = _read_json_tokens(config)
    return _build_theme_from_tokens(tokens)


def load_ags_theme(path: Path | None = None) -> Theme | None:
    """Construye un tema Qt a partir de los colores de AGS/Matugen (respaldo).

    Solo se lee el archivo ``_variables.scss`` sin ejecutar AGS.
    """
    config = path or ags_config_path()
    if config is None:
        return None
    variables = _read_scss_variables(config)
    if not variables:
        return None
    tokens: dict[str, str | bool] = {}
    for name in variables:
        resolved = _resolve_scss(name, variables)
        if resolved is not None:
            tokens[_normalize_token_key(name)] = resolved
    return _build_theme_from_tokens(tokens)


def detect_theme() -> Theme:
    """Elige el tema según Quickshell/Matugen, AGS, el sistema o la variable de entorno."""
    override = os.environ.get("ARCH_UPDATER_THEME", "").strip().lower()
    if override in {"dark", "light"}:
        return DARK if override == "dark" else LIGHT

    if not _env_flag("ARCH_UPDATER_NO_SHELL_THEME"):
        if not _env_flag("ARCH_UPDATER_NO_QUICKSHELL"):
            quickshell = load_quickshell_theme()
            if quickshell is not None:
                return quickshell
        if not _env_flag("ARCH_UPDATER_NO_AGS"):
            ags = load_ags_theme()
            if ags is not None:
                return ags

    app = QGuiApplication.instance()
    if app is not None:
        try:
            scheme = app.styleHints().colorScheme()
        except AttributeError:  # pragma: no cover - Qt muy antiguo
            scheme = None
        if scheme == Qt.ColorScheme.Light:
            return LIGHT
        if scheme == Qt.ColorScheme.Dark:
            return DARK
    return DARK


def theme_watch_target() -> Path | None:
    """Devuelve el archivo de paleta activo que conviene vigilar para recarga en vivo."""
    override = os.environ.get("ARCH_UPDATER_THEME", "").strip().lower()
    if override in {"dark", "light"} or _env_flag("ARCH_UPDATER_NO_SHELL_THEME"):
        return None

    if not _env_flag("ARCH_UPDATER_NO_QUICKSHELL"):
        explicit = os.environ.get("ARCH_UPDATER_QUICKSHELL_CONFIG")
        if explicit:
            return Path(explicit).expanduser()
        found = quickshell_config_path()
        if found is not None:
            return found
        qs_dir = _config_home() / "quickshell" / "config"
        if qs_dir.is_dir():
            return qs_dir / "colors.json"

    if not _env_flag("ARCH_UPDATER_NO_AGS"):
        explicit_ags = os.environ.get("ARCH_UPDATER_AGS_CONFIG")
        if explicit_ags:
            return Path(explicit_ags).expanduser()
        found_ags = ags_config_path()
        if found_ags is not None:
            return found_ags

    return None


class ThemeWatcher(QObject):
    """Vigila el archivo de colores de Matugen/Quickshell y avisa si cambia."""

    themeChanged = Signal(object)

    def __init__(
        self,
        current_theme: Theme,
        target: Path | None = None,
        parent: QObject | None = None,
        debounce_ms: int = 120,
    ):
        super().__init__(parent)
        self._current = current_theme
        self._target = target if target is not None else theme_watch_target()
        self._debounce_ms = max(0, debounce_ms)
        self._watcher: QFileSystemWatcher | None = None
        self._retry_pending = False

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self._debounce_ms)
        self._timer.timeout.connect(self._reload)

        if self._target is not None:
            self._watcher = QFileSystemWatcher(self)
            self._watcher.fileChanged.connect(self._schedule_reload)
            self._watcher.directoryChanged.connect(self._schedule_reload)
            self._sync_watches()

    @property
    def target(self) -> Path | None:
        return self._target

    def set_current_theme(self, theme: Theme) -> None:
        self._current = theme

    def stop(self) -> None:
        self._timer.stop()
        if self._watcher is not None:
            files = self._watcher.files()
            if files:
                self._watcher.removePaths(files)
            dirs = self._watcher.directories()
            if dirs:
                self._watcher.removePaths(dirs)

    def _sync_watches(self) -> None:
        if self._watcher is None or self._target is None:
            return
        parent_dir = self._target.parent
        if parent_dir.is_dir():
            parent_str = str(parent_dir)
            if parent_str not in self._watcher.directories():
                self._watcher.addPath(parent_str)
        if self._target.is_file():
            file_str = str(self._target)
            if file_str not in self._watcher.files():
                self._watcher.addPath(file_str)

    def _schedule_reload(self, _path: str = "") -> None:
        self._retry_pending = False
        self._timer.start(self._debounce_ms)

    def _load_target_theme(self) -> Theme | None:
        if self._target is None:
            return None
        if self._target.suffix.lower() == ".json":
            return load_quickshell_theme(self._target)
        return load_ags_theme(self._target)

    def _reload(self) -> None:
        self._sync_watches()
        if self._target is None:
            return
        loaded = self._load_target_theme()
        if loaded is None:
            # Matugen puede truncar y reescribir el JSON en dos pasos; reintentamos una vez.
            if self._target.is_file() and not self._retry_pending:
                self._retry_pending = True
                self._timer.start(max(200, self._debounce_ms))
            return
        self._retry_pending = False
        if loaded != self._current:
            self._current = loaded
            self.themeChanged.emit(loaded)


def _palette(theme: Theme) -> QPalette:
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: theme.bg,
        QPalette.ColorRole.WindowText: theme.text,
        QPalette.ColorRole.Base: theme.surface,
        QPalette.ColorRole.AlternateBase: theme.surface_alt,
        QPalette.ColorRole.Text: theme.text,
        QPalette.ColorRole.PlaceholderText: theme.faint,
        QPalette.ColorRole.Button: theme.surface_alt,
        QPalette.ColorRole.ButtonText: theme.text,
        QPalette.ColorRole.BrightText: theme.on_accent,
        QPalette.ColorRole.Highlight: theme.accent,
        QPalette.ColorRole.HighlightedText: theme.on_accent,
        QPalette.ColorRole.Link: theme.accent,
        QPalette.ColorRole.ToolTipBase: theme.surface,
        QPalette.ColorRole.ToolTipText: theme.text,
        QPalette.ColorRole.Mid: theme.border,
        QPalette.ColorRole.Dark: theme.border_strong,
    }
    for role, value in roles.items():
        palette.setColor(role, QColor(value))
    return palette


def ensure_theme(app, theme: Theme | None = None) -> Theme:
    """Aplica el tema a la aplicación y devuelve el tema usado."""
    theme = theme or detect_theme()
    current_style = app.style()
    if current_style is None or current_style.objectName().lower() != "fusion":
        app.setStyle("Fusion")
    app.setPalette(_palette(theme))
    app.setStyleSheet(build_stylesheet(theme))
    return theme


def build_stylesheet(theme: Theme) -> str:
    """Construye la hoja de estilos completa para el tema indicado."""
    return Template(_QSS).substitute(
        name=theme.name,
        bg=theme.bg,
        surface=theme.surface,
        surface_alt=theme.surface_alt,
        surface_hover=theme.surface_hover,
        border=theme.border,
        border_strong=theme.border_strong,
        text=theme.text,
        muted=theme.muted,
        faint=theme.faint,
        accent=theme.accent,
        accent_hover=theme.accent_hover,
        accent_pressed=theme.accent_pressed,
        accent_text=theme.accent_text,
        accent_soft=theme.accent_soft,
        accent_soft_hover=theme.accent_soft_hover,
        accent_border=theme.accent_border,
        on_accent=theme.on_accent,
        warning=theme.warning,
        warning_bg=theme.warning_bg,
        warning_border=theme.warning_border,
        warning_soft=theme.warning_soft,
        warning_soft_hover=theme.warning_soft_hover,
        warning_border_soft=theme.warning_border_soft,
        success=theme.success,
        danger=theme.danger,
        selection=theme.selection,
        terminal_bg=theme.terminal_bg,
    )


_QSS = """
QMainWindow, QDialog {
    background-color: $bg;
}
QWidget#central {
    background-color: $bg;
}
QWidget#header {
    background: transparent;
}

QMenu {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 6px;
}
QMenu::item {
    padding: 7px 26px 7px 12px;
    border-radius: 7px;
    color: $text;
}
QMenu::item:selected {
    background-color: $accent_soft;
    color: $accent_text;
}
QMenu::item:disabled {
    color: $faint;
}
QMenu::separator {
    height: 1px;
    background-color: $border;
    margin: 6px 8px;
}

QLabel {
    background: transparent;
    color: $text;
}
QLabel#appTitle {
    font-size: 20px;
    font-weight: 700;
}
QLabel#appSubtitle {
    font-size: 12px;
    color: $muted;
}
QLabel#statusPillText {
    font-size: 12px;
    color: $muted;
}
QFrame#statusPill {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: 13px;
}
QLabel#noticeIcon {
    color: $warning;
    font-size: 16px;
}
QLabel#noticeLabel {
    color: $text;
    font-size: 12px;
}
QLabel#statusText {
    color: $muted;
    font-size: 12px;
}
QLabel#countsText {
    color: $faint;
    font-size: 12px;
}
QLabel#sectionTitle {
    color: $muted;
    font-size: 11px;
    font-weight: 600;
    padding-left: 4px;
}
QLabel#hintText {
    color: $faint;
    font-size: 11px;
}

QPushButton {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 7px 13px;
    color: $text;
    font-weight: 500;
    min-height: 18px;
}
QPushButton:hover {
    background-color: $surface_hover;
    border-color: $border_strong;
}
QPushButton:pressed {
    background-color: $surface;
}
QPushButton:focus {
    border-color: $accent;
}
QPushButton:disabled {
    background-color: $surface;
    border-color: $border;
    color: $faint;
}
QPushButton[variant="primary"] {
    background-color: $accent;
    border-color: $accent;
    color: $on_accent;
    font-weight: 600;
}
QPushButton[variant="primary"]:hover {
    background-color: $accent_hover;
    border-color: $accent_hover;
}
QPushButton[variant="primary"]:pressed {
    background-color: $accent_pressed;
    border-color: $accent_pressed;
}
QPushButton[variant="primary"]:disabled {
    background-color: $accent_soft;
    border-color: transparent;
    color: $faint;
}
QPushButton[variant="tonal"] {
    background-color: $accent_soft;
    border-color: $accent_border;
    color: $accent_text;
    font-weight: 600;
}
QPushButton[variant="tonal"]:hover {
    background-color: $accent_soft_hover;
    border-color: $accent;
}
QPushButton[variant="tonal"]:pressed {
    background-color: $accent_soft;
}
QPushButton[variant="tonal"]:disabled {
    background-color: $surface;
    border-color: $border;
    color: $faint;
}
QPushButton[variant="ghost"] {
    background: transparent;
    border-color: transparent;
    color: $muted;
}
QPushButton[variant="ghost"]:hover {
    background-color: $surface_hover;
    color: $text;
}
QPushButton[variant="ghost"]:pressed {
    background-color: $surface_alt;
}
QPushButton[variant="ghost"]:focus {
    border-color: $border_strong;
}
QPushButton[variant="ghost"]:disabled {
    background: transparent;
    border-color: transparent;
    color: $faint;
}
QPushButton[variant="warning"] {
    background-color: $warning_soft;
    border-color: $warning_border_soft;
    color: $warning;
    font-weight: 600;
}
QPushButton[variant="warning"]:hover {
    background-color: $warning_soft_hover;
    border-color: $warning;
}
QPushButton[variant="warning"]:pressed {
    background-color: $warning_soft;
}
QPushButton[variant="warning"]:disabled {
    background-color: $surface;
    border-color: $border;
    color: $faint;
}

QLineEdit {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 8px 12px;
    color: $text;
    selection-background-color: $selection;
    selection-color: $text;
}
QLineEdit:hover {
    border-color: $border_strong;
}
QLineEdit:focus {
    border-color: $accent;
}
QLineEdit:disabled {
    color: $faint;
}
QLineEdit QToolButton {
    background: transparent;
    border: none;
    padding: 0;
    margin: 0;
}

QFrame#tabCard {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 16px;
}
QFrame#downgradeSidePanel {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: 12px;
}
QFrame#downgradeVersionSummary {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 10px;
}
QLabel#downgradePackageName {
    color: $text;
    font-size: 16px;
    font-weight: 700;
}
QLabel#versionCaption {
    color: $muted;
    font-size: 11px;
    font-weight: 600;
}
QLabel#versionCurrent {
    color: #7ed491;
    font-size: 15px;
    font-weight: 700;
}
QLabel#versionOld {
    color: #f07178;
    font-size: 15px;
    font-weight: 700;
}
QLabel#versionTarget {
    color: #e6b450;
    font-size: 15px;
    font-weight: 700;
}
QLabel#downgradeArrow {
    color: $muted;
    font-size: 18px;
}
QLabel#detailDescription {
    color: $muted;
    font-size: 12px;
}
QFrame#detailInfoCard {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 10px;
}
QLabel#detailKey {
    color: $muted;
    font-size: 12px;
    font-weight: 500;
    padding: 2px 0;
}
QLabel#detailValue {
    color: $text;
    font-size: 12px;
    font-weight: 600;
    padding: 2px 0;
}
QFrame#terminalDrawer {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 16px;
}
QWidget#terminalDrawerBar {
    background: transparent;
}
QStackedWidget#terminalDrawerContent {
    background: transparent;
}
QFrame#notice {
    background-color: $warning_bg;
    border: 1px solid $warning_border;
    border-radius: 12px;
}
QFrame#toolbarSeparator {
    background-color: $border;
    border: none;
}

QTableView#updatesTable {
    background: transparent;
    alternate-background-color: $surface_alt;
    border: none;
    gridline-color: transparent;
    selection-background-color: $selection;
    selection-color: $text;
    font-size: 13px;
}
QTableView#updatesTable::item {
    padding: 0 10px;
    border: none;
}
QTableView#updatesTable::item:selected {
    background-color: $selection;
}
QHeaderView {
    background: transparent;
}
QHeaderView::section {
    background: transparent;
    color: $muted;
    border: none;
    border-bottom: 1px solid $border;
    padding: 9px 10px;
    font-size: 11px;
    font-weight: 600;
}
QHeaderView::section:hover {
    color: $text;
}
QTableCornerButton::section {
    background-color: $surface;
    border: none;
}

QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background-color: $border_strong;
    min-height: 24px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background-color: $muted;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
    background: transparent;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background-color: $border_strong;
    min-width: 24px;
    border-radius: 4px;
}
QScrollBar::handle:horizontal:hover {
    background-color: $muted;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
    background: transparent;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
}

QSplitter::handle {
    background: transparent;
}
QSplitter::handle:vertical {
    height: 10px;
}
QSplitter::handle:hover {
    background-color: $accent_soft;
    border-radius: 3px;
}

QPlainTextEdit#logText {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 8px;
    color: $text;
    selection-background-color: $selection;
    font-family: "JetBrainsMono Nerd Font Mono", "JetBrains Mono", "Fira Code", monospace;
    font-size: 12px;
}

QStatusBar {
    background: transparent;
    border-top: 1px solid $border;
    color: $muted;
}
QStatusBar::item {
    border: none;
}

QToolTip {
    background-color: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: 6px;
    padding: 6px 8px;
}

QMessageBox {
    background-color: $surface;
}
QMessageBox QLabel {
    color: $text;
}
QMessageBox QPushButton {
    min-width: 80px;
}
"""
