"""Tests de la integración de colores con kitty, Quickshell y AGS."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from PySide6.QtWidgets import QApplication

    from archupdater.ui.main_window import MainWindow
    from archupdater.ui.terminal import EmbeddedTerminal
    from archupdater.ui.terminal_palette import (
        TerminalPalette,
        load_terminal_palette,
        normalize_color,
    )
    from archupdater.ui.theme import (
        ThemeWatcher,
        detect_theme,
        load_ags_theme,
        load_quickshell_theme,
    )
except Exception:  # pragma: no cover - PySide6 no instalado
    QApplication = None
    MainWindow = None
    EmbeddedTerminal = None
    TerminalPalette = None
    load_terminal_palette = None
    normalize_color = None
    ThemeWatcher = None
    detect_theme = None
    load_ags_theme = None
    load_quickshell_theme = None


@unittest.skipIf(QApplication is None, "PySide6 no está instalado")
class TerminalPaletteTests(unittest.TestCase):
    def test_normalize_color(self):
        self.assertEqual(normalize_color("#ABC"), "#aabbcc")
        self.assertEqual(normalize_color("rgba(17, 20, 14, 1)"), "#11140e")
        self.assertEqual(normalize_color("rgb(255, 0, 0)"), "#ff0000")
        self.assertIsNone(normalize_color("no-es-un-color"))

    def test_kitty_palette_with_include(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "colors.conf").write_text(
                "color1 #BF616A\n"
                "background #000000\n",
                encoding="utf-8",
            )
            config = root / "kitty.conf"
            config.write_text(
                "include colors.conf\n"
                "foreground #D8DEE9\n"
                "cursor #D8DEE9\n"
                "cursor_text_color #2E3440\n"
                "selection_background #88C0D0\n"
                "selection_foreground #2E3440\n"
                "color3 #EBCB8B\n"
                "color4 #81A1C1\n"
                "color8 #4C566A\n"
                "font_family JetBrainsMono Nerd Font\n"
                "font_size 11.0\n"
                "window_padding_width 12\n",
                encoding="utf-8",
            )

            palette = load_terminal_palette(config)

            self.assertEqual(palette.foreground, "#d8dee9")
            self.assertEqual(palette.background, "#000000")
            self.assertEqual(palette.cursor, "#d8dee9")
            self.assertEqual(palette.cursor_text, "#2e3440")
            self.assertEqual(palette.selection_background, "#88c0d0")
            self.assertEqual(palette.selection_foreground, "#2e3440")
            self.assertEqual(palette.ansi["red"], "#bf616a")
            self.assertEqual(palette.ansi["brown"], "#ebcb8b")
            self.assertEqual(palette.ansi["yellow"], "#ebcb8b")
            self.assertEqual(palette.ansi["blue"], "#81a1c1")
            self.assertEqual(palette.ansi["brightblack"], "#4c566a")
            self.assertEqual(palette.font_family, "JetBrainsMono Nerd Font")
            self.assertEqual(palette.font_size, 11.0)
            self.assertEqual(palette.padding, 12)

    def test_missing_kitty_config_falls_back(self):
        palette = load_terminal_palette(Path("/ruta/que-no-existe/kitty.conf"))
        self.assertIsInstance(palette, TerminalPalette)
        self.assertEqual(palette.source, "default")
        self.assertEqual(palette.background, "#1e2227")


@unittest.skipIf(QApplication is None, "PySide6 no está instalado")
class AgsThemeTests(unittest.TestCase):
    SCSS = """
    /* Generado por Matugen */
    $background: rgba(17, 20, 14, 1);
    $on_background: rgba(226, 227, 217, 1);
    $on_surface: rgba(226, 227, 217, 1);
    $on_surface_variant: rgba(196, 200, 186, 1);
    $outline: rgba(142, 146, 133, 1);
    $outline_variant: rgba(68, 72, 62, 1);
    $surface_container: rgba(30, 33, 26, 1);
    $surface_container_high: rgba(40, 43, 36, 1);
    $surface_container_highest: rgba(51, 54, 46, 1);
    $surface_container_lowest: rgba(12, 15, 9, 1);
    $primary: rgba(175, 209, 140, 1);
    $on_primary: rgba(29, 55, 3, 1);
    $error: rgba(255, 180, 171, 1);
    $error_container: rgba(147, 0, 10, 1);
    $tertiary: rgba(160, 207, 205, 1);
    $accent_green: #afbea2;
    $darkmode: true;
    """

    def _write(self, text: str) -> Path:
        tmp = tempfile.NamedTemporaryFile(
            "w", suffix=".scss", delete=False, encoding="utf-8"
        )
        self.addCleanup(lambda: Path(tmp.name).unlink(missing_ok=True))
        tmp.write(text)
        tmp.close()
        return Path(tmp.name)

    def test_dark_theme_from_ags(self):
        theme = load_ags_theme(self._write(self.SCSS))
        self.assertIsNotNone(theme)
        self.assertEqual(theme.name, "dark")
        self.assertEqual(theme.bg, "#11140e")
        self.assertEqual(theme.surface, "#1e211a")
        self.assertEqual(theme.surface_alt, "#282b24")
        self.assertEqual(theme.text, "#e2e3d9")
        self.assertEqual(theme.accent, "#afd18c")
        self.assertEqual(theme.on_accent, "#1d3703")
        self.assertEqual(theme.warning, "#ffb4ab")
        self.assertEqual(theme.success, "#afbea2")
        self.assertEqual(theme.terminal_bg, "#0c0f09")

    def test_light_theme_from_ags(self):
        light = (
            self.SCSS.replace("rgba(17, 20, 14, 1)", "rgba(250, 250, 244, 1)")
            .replace("rgba(226, 227, 217, 1)", "rgba(26, 28, 24, 1)")
            .replace("$darkmode: true;", "$darkmode: false;")
        )
        theme = load_ags_theme(self._write(light))
        self.assertIsNotNone(theme)
        self.assertEqual(theme.name, "light")
        self.assertEqual(theme.bg, "#fafaf4")
        self.assertEqual(theme.text, "#1a1c18")

    def test_missing_ags_file_returns_none(self):
        self.assertIsNone(load_ags_theme(Path("/ruta/que-no-existe/_variables.scss")))


@unittest.skipIf(QApplication is None, "PySide6 no está instalado")
class QuickshellThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    DARK_JSON = {
        "background": "#131412",
        "onBackground": "#e4e2df",
        "onSurface": "#e4e2df",
        "onSurfaceVariant": "#c8c6c3",
        "outline": "#91918e",
        "outlineVariant": "#474745",
        "surfaceContainer": "#1f201e",
        "surfaceContainerHigh": "#2a2a28",
        "surfaceContainerHighest": "#343533",
        "surfaceContainerLowest": "#0e0e0d",
        "primary": "#becab7",
        "onPrimary": "#293326",
        "error": "#ffb4ab",
        "errorContainer": "#93000a",
        "tertiary": "#baccb2",
        "darkMode": True,
    }

    def test_dark_theme_from_quickshell_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "colors.json"
            path.write_text(json.dumps(self.DARK_JSON), encoding="utf-8")

            theme = load_quickshell_theme(path)
            self.assertIsNotNone(theme)
            self.assertEqual(theme.name, "dark")
            self.assertEqual(theme.bg, "#131412")
            self.assertEqual(theme.surface, "#1f201e")
            self.assertEqual(theme.surface_alt, "#2a2a28")
            self.assertEqual(theme.surface_hover, "#343533")
            self.assertEqual(theme.border, "#474745")
            self.assertEqual(theme.text, "#e4e2df")
            self.assertEqual(theme.accent, "#becab7")
            self.assertEqual(theme.on_accent, "#293326")
            self.assertEqual(theme.warning, "#ffb4ab")
            self.assertEqual(theme.success, "#baccb2")
            self.assertEqual(theme.terminal_bg, "#0e0e0d")

    def test_light_theme_from_quickshell_json(self):
        light = dict(
            self.DARK_JSON,
            background="#fafaf4",
            onBackground="#1a1c18",
            onPrimaryContainer="#141e12",
            darkMode=False,
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "colors.json"
            path.write_text(json.dumps(light), encoding="utf-8")

            theme = load_quickshell_theme(path)
            self.assertIsNotNone(theme)
            self.assertEqual(theme.name, "light")
            self.assertEqual(theme.bg, "#fafaf4")
            self.assertEqual(theme.text, "#1a1c18")
            self.assertEqual(theme.accent_text, "#141e12")

    def test_missing_or_invalid_quickshell_file_returns_none(self):
        self.assertIsNone(load_quickshell_theme(Path("/ruta/que-no-existe/colors.json")))
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "colors.json"
            broken.write_text("{invalido", encoding="utf-8")
            self.assertIsNone(load_quickshell_theme(broken))

    def test_detect_theme_prefers_quickshell_over_ags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            qs_file = root / "quickshell" / "config" / "colors.json"
            qs_file.parent.mkdir(parents=True)
            qs_file.write_text(json.dumps(self.DARK_JSON), encoding="utf-8")

            ags_file = root / "ags" / "style" / "abstracts" / "_variables.scss"
            ags_file.parent.mkdir(parents=True)
            ags_file.write_text(
                "$background: #111111;\n$on_background: #eeeeee;\n$primary: #ff0000;\n",
                encoding="utf-8",
            )

            env = {"XDG_CONFIG_HOME": str(root)}
            with patch.dict(os.environ, env, clear=False):
                for key in (
                    "ARCH_UPDATER_THEME",
                    "ARCH_UPDATER_QUICKSHELL_CONFIG",
                    "ARCH_UPDATER_AGS_CONFIG",
                    "ARCH_UPDATER_NO_QUICKSHELL",
                    "ARCH_UPDATER_NO_AGS",
                    "ARCH_UPDATER_NO_SHELL_THEME",
                ):
                    os.environ.pop(key, None)
                theme = detect_theme()
                self.assertEqual(theme.bg, "#131412")
                self.assertEqual(theme.accent, "#becab7")

    def test_theme_watcher_and_main_window_live_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            colors_path = Path(tmp) / "colors.json"
            colors_path.write_text(json.dumps(self.DARK_JSON), encoding="utf-8")
            initial = load_quickshell_theme(colors_path)

            window = MainWindow(
                auto_refresh=False,
                start_terminal=False,
                theme=initial,
                watch_theme=False,
            )
            watcher = ThemeWatcher(
                current_theme=initial,
                target=colors_path,
                parent=window,
                debounce_ms=20,
            )
            watcher.themeChanged.connect(window.apply_theme)
            try:
                updated_data = dict(
                    self.DARK_JSON,
                    background="#101820",
                    primary="#80d4ff",
                    outlineVariant="#304050",
                )
                # Simula escritura atómica (como hace Matugen al regenerar).
                tmp_file = Path(tmp) / "colors.json.tmp"
                tmp_file.write_text(json.dumps(updated_data), encoding="utf-8")
                os.replace(tmp_file, colors_path)

                deadline = time.monotonic() + 1.5
                while time.monotonic() < deadline and window.theme.accent != "#80d4ff":
                    self.app.processEvents()
                    time.sleep(0.02)

                self.assertEqual(window.theme.bg, "#101820")
                self.assertEqual(window.theme.accent, "#80d4ff")
                self.assertIn("#80d4ff", self.app.styleSheet())
                self.assertIn("border: 1px solid #304050", window.terminal.styleSheet())
            finally:
                watcher.stop()
                window.close()


@unittest.skipIf(QApplication is None, "PySide6 no está instalado")
class EmbeddedTerminalPaletteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_kitty_palette_is_applied_to_widget(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "kitty.conf"
            config.write_text(
                "foreground #D8DEE9\n"
                "background #000000\n"
                "color1 #BF616A\n"
                "cursor #D8DEE9\n"
                "cursor_text_color #2E3440\n",
                encoding="utf-8",
            )
            palette = load_terminal_palette(config)

        terminal = EmbeddedTerminal(palette=palette, border_color="#44483e")
        try:
            style = terminal.styleSheet()
            self.assertIn("background-color: #000000", style)
            self.assertIn("color: #d8dee9", style)
            self.assertIn("border: 1px solid #44483e", style)
            self.assertEqual(terminal._resolve_color("red", ""), "#bf616a")
            self.assertEqual(
                terminal._resolve_color("default", "#123456"), "#123456"
            )
        finally:
            terminal.close()


if __name__ == "__main__":
    unittest.main()
