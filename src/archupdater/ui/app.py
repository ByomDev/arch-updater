"""Arranque de la interfaz gráfica."""

from __future__ import annotations

import sys


def run_gui(argv: list[str] | None = None) -> int:
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from .main_window import MainWindow
    from .theme import ensure_theme

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("arch-updater")
    app.setApplicationDisplayName("Actualizador de Arch")
    app.setOrganizationName("arch-updater")
    app.setDesktopFileName("arch-updater")

    theme = ensure_theme(app)

    icon = QIcon.fromTheme("system-software-update")
    app.setWindowIcon(icon)

    window = MainWindow(theme=theme)
    window.setWindowIcon(icon)
    window.show()
    return app.exec()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(run_gui())
