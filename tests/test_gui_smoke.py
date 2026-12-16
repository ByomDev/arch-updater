"""Smoke test de la interfaz (sin pantalla, usando el plugin offscreen)."""

import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_PLATFORMTHEME", "generic")
os.environ.setdefault("XDG_CONFIG_HOME", tempfile.mkdtemp(prefix="archupdater-test-"))

try:
    from PySide6.QtWidgets import QApplication
except Exception:  # pragma: no cover - PySide6 no instalado
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 no está instalado")
class GuiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_window_and_filters(self):
        from archupdater.models import UpdateItem
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            self.assertEqual(window.tabs.count(), 4)
            self.assertEqual(window.tabs.tabText(3), "Revertir")
            self.assertTrue(window.tabs.tabText(0).startswith("Todo"))
            self.assertTrue(window.tabs.tabText(1).startswith("Pacman"))
            self.assertTrue(window.tabs.tabText(2).startswith("AUR"))
            self.assertIs(window.tabs.widget(3), window.downgrade_panel)
            window.model.set_items(
                [
                    UpdateItem("firefox", "repo", "extra", "141.0-1", "142.0-1"),
                    UpdateItem("yay-git", "aur", "aur", "12.0-1", "12.1-1", held=True),
                ]
            )
            window.proxies["repo"].invalidate()
            window.proxies["aur"].invalidate()
            window.proxies["all"].invalidate()
            self.assertEqual(window.proxies["repo"].rowCount(), 1)
            self.assertEqual(window.proxies["aur"].rowCount(), 1)
            self.assertEqual(window.proxies["all"].rowCount(), 2)
            self.assertEqual(window.model.columnCount(), 6)
        finally:
            window.close()

    def test_animated_tabs_and_links_toggle(self):
        from archupdater.models import UpdateItem
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            window.model.set_items(
                [
                    UpdateItem("firefox", "repo", "extra", "1", "2"),
                    UpdateItem("vesktop", "aur", "aur", "1", "2"),
                ]
            )
            self.assertIs(window.tabs.currentWidget(), window.panels["all"])

            window.tabs.setCurrentIndex(1)
            self.assertEqual(window.tabs.currentIndex(), 1)
            self.assertIs(window.tabs.currentWidget(), window.panels["repo"])
            self.assertEqual(window.tabs.tabBar().current_index(), 1)

            self.assertTrue(window.views["all"].isColumnHidden(1))
            window.show_links_action.setChecked(True)
            self.assertFalse(window.views["all"].isColumnHidden(1))
            window.show_links_action.setChecked(False)
            self.assertTrue(window.views["all"].isColumnHidden(1))
        finally:
            window.close()

    def test_terminal_drawer_opens_and_closes(self):
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            drawer = window.terminal_drawer
            self.assertFalse(drawer.is_expanded())
            self.assertFalse(window.terminal_action.isChecked())

            window._show_terminal()
            self.assertTrue(drawer.is_expanded())
            self.assertEqual(drawer.currentIndex(), 1)
            self.assertTrue(window.terminal_action.isChecked())
            self.assertFalse(window.logs_action.isChecked())

            # Pulsar de nuevo la acción marcada no debe dejar el menú sin marcar.
            window.terminal_action.trigger()
            self.assertTrue(window.terminal_action.isChecked())

            window._show_logs()
            self.assertEqual(drawer.currentIndex(), 0)
            self.assertTrue(window.logs_action.isChecked())
            self.assertFalse(window.terminal_action.isChecked())

            drawer.collapse(animate=False)
            self.assertFalse(drawer.is_expanded())
            self.assertFalse(window.logs_action.isChecked())
            self.assertFalse(window.terminal_action.isChecked())

            # El atajo/menú abre Terminal, no Logs.
            drawer.toggle()
            self.assertTrue(drawer.is_expanded())
            self.assertEqual(drawer.currentIndex(), 1)
            self.assertTrue(window.terminal_action.isChecked())
        finally:
            window.close()

    def test_hidden_terminal_uses_expanded_size(self):
        """El shell no debe arrancar con el tamaño mínimo de un widget oculto."""
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            window.resize(1240, 780)
            window.show()
            self.app.processEvents()
            self.assertFalse(window.terminal.isVisible())
            cols, rows = window.terminal._compute_size()
            self.assertGreater(cols, 80)
            self.assertGreater(rows, 20)
        finally:
            window.close()

    def test_drawer_tabs_toggle_without_button(self):
        from PySide6.QtWidgets import QMenuBar

        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            drawer = window.terminal_drawer

            # Ya no hay barra de menús ni botón a la derecha del panel.
            self.assertIsNone(window.findChild(QMenuBar))
            self.assertIsNotNone(window.menu_btn)
            self.assertTrue(window.app_menu.actions())
            self.assertFalse(hasattr(drawer, "_toggle"))

            self.assertFalse(drawer.is_expanded())
            drawer._on_tab_clicked(0)
            self.assertTrue(drawer.is_expanded())
            self.assertEqual(drawer.currentIndex(), 0)

            # Otro clic en la pestaña activa repliega el panel.
            drawer._on_tab_clicked(0)
            self.assertFalse(drawer.is_expanded())

            drawer._on_tab_clicked(1)
            self.assertTrue(drawer.is_expanded())
            self.assertEqual(drawer.currentIndex(), 1)
            drawer._on_tab_clicked(1)
            self.assertFalse(drawer.is_expanded())
        finally:
            window.close()

    def test_search_filter(self):
        from archupdater.models import UpdateItem
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            window.model.set_items(
                [
                    UpdateItem("firefox", "repo", "extra", "1", "2"),
                    UpdateItem("linux", "repo", "core", "1", "2"),
                ]
            )
            window.search.setText("fire")
            self.assertEqual(window.proxies["all"].rowCount(), 1)
            window.search.setText("")
            self.assertEqual(window.proxies["all"].rowCount(), 2)
        finally:
            window.close()

    def test_hold_and_release_buttons_keep_window_alive(self):
        """Regresión: pulsar Mantener/Liberar cerraba la app (segfault)."""
        from PySide6.QtCore import Qt

        from archupdater.models import UpdateItem
        from archupdater.services.checker import Report
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            items = [
                UpdateItem(
                    "python-markdown",
                    "repo",
                    "extra",
                    "3.11.2-1",
                    "3.11.3-1",
                    url="https://archlinux.org/packages/extra/any/python-markdown/",
                )
            ]
            window.report = Report(items=items, tools={"aur_helper": "yay"})
            window.model.set_items(items)
            window._update_counts()

            view = window.tabs.currentWidget()
            view.selectRow(0)
            self.assertEqual(len(window._selected_items()), 1)

            window.hold_btn.click()
            self.assertTrue(items[0].held)
            self.assertIn("python-markdown", window.holds.load())
            self.assertEqual(window.model.index(0, 5).data(), "EN ESPERA")
            self.assertEqual(window.panels["all"].package_name.text(), "python-markdown")
            self.assertEqual(window.panels["all"].current_version.text(), "3.11.2-1")
            self.assertEqual(window.panels["all"].new_version.text(), "3.11.3-1")
            self.assertEqual(window.panels["all"].hold_toggle_btn.text(), "Liberar")
            # Sigue seleccionado para poder liberarlo sin volver a buscarlo.
            self.assertEqual(len(window._selected_items()), 1)

            window.release_btn.click()
            self.assertFalse(items[0].held)
            self.assertNotIn("python-markdown", window.holds.load())
            self.assertEqual(window.model.index(0, 5).data(), "—")
            self.assertEqual(window.panels["all"].hold_toggle_btn.text(), "Mantener")
        finally:
            window.close()

    def test_hold_with_state_column_sorted(self):
        """Ordenar por ESTADO y cambiar un hold no debe cerrar la app."""
        from PySide6.QtCore import Qt

        from archupdater.models import UpdateItem
        from archupdater.services.checker import Report
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            items = [
                UpdateItem("firefox", "repo", "extra", "1", "2"),
                UpdateItem("linux", "repo", "core", "1", "2"),
            ]
            window.report = Report(items=items, tools={"aur_helper": "yay"})
            window.model.set_items(items)
            window._update_counts()

            view = window.tabs.currentWidget()
            view.sortByColumn(5, Qt.AscendingOrder)
            view.selectRow(0)
            window.hold_btn.click()
            self.assertTrue(any(item.held for item in items))
            self.assertEqual(window.proxies["all"].rowCount(), 2)
        finally:
            window.close()

    def test_version_colors_and_delegate(self):
        from pathlib import Path

        from PySide6.QtCore import Qt

        from archupdater.models import UpdateItem
        from archupdater.services.downgrade import (
            CachedPackage,
            DowngradeCandidate,
        )
        from archupdater.ui.table_model import (
            GREEN,
            GREY,
            RED,
            SORT_ROLE,
            YELLOW,
            DowngradePackageModel,
            DowngradeVersionModel,
            UpdateTableModel,
        )
        from archupdater.ui.theme import DARK
        from archupdater.ui.widgets import TableColorDelegate, UpdateTableView

        item = UpdateItem("firefox", "repo", "extra", "141.0-1", "142.0-1")
        model = UpdateTableModel([item])
        self.assertEqual(model.index(0, 2).data(Qt.ForegroundRole).color(), RED)
        self.assertEqual(model.index(0, 3).data(Qt.ForegroundRole).color(), GREEN)

        package = CachedPackage(
            "firefox",
            "141.0-1",
            "x86_64",
            Path("/var/cache/pacman/pkg/firefox-141.0-1-x86_64.pkg.tar.zst"),
            "pacman",
        )
        with_cache = DowngradeCandidate("firefox", "142.0-1", [package])
        package_model = DowngradePackageModel([with_cache])
        self.assertEqual(
            package_model.index(0, 1).data(Qt.ForegroundRole).color(), GREEN
        )
        self.assertEqual(
            package_model.index(0, 2).data(Qt.ForegroundRole).color(), YELLOW
        )
        self.assertEqual(package_model.index(0, 2).data(), "1 versión")
        self.assertEqual(package_model.index(0, 0).data(SORT_ROLE), "firefox")

        version_model = DowngradeVersionModel(with_cache)
        self.assertEqual(
            version_model.index(0, 0).data(Qt.ForegroundRole).color(), YELLOW
        )

        view = UpdateTableView(DARK)
        self.assertIsInstance(view.itemDelegate(), TableColorDelegate)

    def test_revert_tab_lists_and_filters_cached_packages(self):
        from pathlib import Path

        from archupdater.services.downgrade import (
            CachedPackage,
            DowngradeCandidate,
            DowngradeReport,
        )
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            self.assertFalse(hasattr(window, "downgrade_btn"))
            self.assertFalse(hasattr(window, "downgrade_action"))
            firefox = DowngradeCandidate(
                "firefox",
                "142.0-1",
                [
                    CachedPackage(
                        "firefox",
                        "141.0-1",
                        "x86_64",
                        Path("/var/cache/pacman/pkg/firefox-141.0-1-x86_64.pkg.tar.zst"),
                        "pacman",
                    ),
                    CachedPackage(
                        "firefox",
                        "140.0-1",
                        "x86_64",
                        Path("/var/cache/pacman/pkg/firefox-140.0-1-x86_64.pkg.tar.zst"),
                        "paru",
                    ),
                ],
            )
            linux = DowngradeCandidate(
                "linux",
                "6.16.1-1",
                [
                    CachedPackage(
                        "linux",
                        "6.16.0-1",
                        "x86_64",
                        Path("/var/cache/pacman/pkg/linux-6.16.0-1-x86_64.pkg.tar.zst"),
                        "pacman",
                    ),
                ],
            )
            report = DowngradeReport(
                candidates=[firefox, linux],
                cache_files=3,
            )
            panel = window.downgrade_panel
            panel._on_scan_report(report)

            self.assertEqual(panel.package_proxy.rowCount(), 2)
            self.assertEqual(
                [
                    panel.package_proxy.index(row, 0).data()
                    for row in range(panel.package_proxy.rowCount())
                ],
                ["firefox", "linux"],
            )
            self.assertEqual(panel.package_proxy.index(0, 2).data(), "2 versiones")
            self.assertEqual(panel.package_proxy.index(1, 2).data(), "1 versión")
            self.assertEqual(panel._current_candidate().name, "firefox")
            self.assertEqual(panel.current_version.text(), "142.0-1")
            self.assertEqual(panel.target_version.text(), "141.0-1")

            window.search.setText("linux")
            self.assertEqual(panel.package_proxy.rowCount(), 1)
            self.assertEqual(panel._current_candidate().name, "linux")
            self.assertEqual(panel.target_version.text(), "6.16.0-1")
            self.assertTrue(panel.downgrade_btn.isEnabled())

            window._open_downgrade("firefox")
            self.assertEqual(window.tabs.currentIndex(), 3)
            self.assertEqual(window.search.text(), "firefox")
            self.assertEqual(panel._current_candidate().name, "firefox")
            self.assertEqual(panel.target_version.text(), "141.0-1")
            self.assertTrue(panel.downgrade_btn.isEnabled())
            window.tabs.setCurrentIndex(0)
        finally:
            window.close()

    def test_revert_panel_emits_downgrade_request(self):
        from pathlib import Path

        from archupdater.services.downgrade import (
            CachedPackage,
            DowngradeCandidate,
            DowngradeReport,
        )
        from archupdater.ui.downgrade_dialog import DowngradePanel
        from archupdater.ui.theme import DARK

        package = CachedPackage(
            "firefox",
            "141.0-1",
            "x86_64",
            Path("/var/cache/pacman/pkg/firefox-141.0-1-x86_64.pkg.tar.zst"),
            "pacman",
        )
        candidate = DowngradeCandidate("firefox", "142.0-1", [package])
        panel = DowngradePanel(DARK)
        try:
            panel._on_scan_report(
                DowngradeReport(candidates=[candidate])
            )
            received = []
            panel.downgradeRequested.connect(
                lambda item, cached: received.append((item.name, cached.version))
            )
            panel.select_package("firefox")
            panel.version_view.selectRow(0)
            panel.downgrade_btn.click()
            self.assertEqual(received, [("firefox", "141.0-1")])
        finally:
            panel.stop_scan()
            panel.deleteLater()

    def test_downgrade_dialog_lists_previous_versions(self):
        from pathlib import Path

        from archupdater.services.downgrade import (
            CachedPackage,
            DowngradeCandidate,
            DowngradeReport,
        )
        from archupdater.ui.downgrade_dialog import DowngradeDialog
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            dialog = DowngradeDialog(
                window.theme,
                window,
                auto_scan=False,
            )
            candidate = DowngradeCandidate(
                name="firefox",
                installed="142.0-1",
                versions=[
                    CachedPackage(
                        name="firefox",
                        version="141.0-1",
                        arch="x86_64",
                        path=Path("/var/cache/pacman/pkg/firefox-141.0-1-x86_64.pkg.tar.zst"),
                        source="pacman",
                        size=1024,
                        mtime=1700000000,
                    ),
                    CachedPackage(
                        name="firefox",
                        version="140.0-1",
                        arch="x86_64",
                        path=Path("/var/cache/pacman/pkg/firefox-140.0-1-x86_64.pkg.tar.zst"),
                        source="pacman",
                        size=2048,
                        mtime=1690000000,
                    ),
                ],
            )
            dialog._on_scan_report(
                DowngradeReport(candidates=[candidate], cache_files=2)
            )

            self.assertEqual(dialog.package_proxy.rowCount(), 1)
            self.assertEqual(dialog.version_model.rowCount(), 2)
            dialog.package_view.selectRow(0)
            self.assertEqual(dialog.version_model.rowCount(), 2)
            self.assertEqual(dialog._current_package().version, "141.0-1")
            dialog.version_view.selectRow(1)
            selection = dialog.selected_downgrade()
            self.assertIsNotNone(selection)
            self.assertEqual(selection[0].name, "firefox")
            self.assertEqual(selection[1].version, "140.0-1")
            self.assertTrue(dialog.downgrade_btn.isEnabled())

            dialog.search.setText("140.0")
            self.assertEqual(dialog.package_proxy.rowCount(), 1)
            dialog.search.setText("no-existe")
            self.assertEqual(dialog.package_proxy.rowCount(), 0)
            self.assertFalse(dialog.downgrade_btn.isEnabled())
            dialog.close()
        finally:
            window.close()

    def test_downgrade_success_can_add_package_to_holds(self):
        from pathlib import Path
        from unittest.mock import patch

        from PySide6.QtWidgets import QMessageBox

        from archupdater.services.holds import HoldsStore
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                window.holds = HoldsStore(Path(tmp) / "holds.json")
                window._pending_downgrade = ("firefox", "142.0-1", "141.0-1")
                with patch(
                    "archupdater.ui.main_window.QMessageBox.question",
                    return_value=QMessageBox.StandardButton.Yes,
                ), patch.object(window, "refresh") as refresh:
                    window._on_downgrade_finished(0)

                self.assertIn("firefox", window.holds.load())
                self.assertEqual(refresh.call_count, 1)
        finally:
            window.close()

    def test_long_versions_and_out_of_date_do_not_crush_name_column(self):
        """Regresión: versiones largas y AUR OBSOLETO aplastaban la columna NOMBRE."""
        from archupdater.models import UpdateItem
        from archupdater.services.checker import Report
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            items = [
                UpdateItem(
                    "antigravity-cli",
                    "aur",
                    "aur",
                    "1.5.9_4515810895593472-1",
                    "1.5.11_6132547114106880-1",
                    url="https://aur.archlinux.org/packages/antigravity-cli",
                    out_of_date=True,
                ),
                UpdateItem(
                    "brave-origin-bin",
                    "aur",
                    "aur",
                    "1:1.99.57-1",
                    "1:1.100.58-1",
                    url="https://aur.archlinux.org/packages/brave-origin-bin",
                ),
                UpdateItem(
                    "dav1d",
                    "repo",
                    "extra",
                    "1.5.4-1",
                    "1.5.5-1",
                    url="https://archlinux.org/packages/extra/x86_64/dav1d/",
                ),
                UpdateItem(
                    "lib32-fontconfig",
                    "repo",
                    "multilib",
                    "2:2.18.3-1",
                    "2:2.18.4-1",
                    url="https://archlinux.org/packages/multilib/x86_64/lib32-fontconfig/",
                ),
            ]
            window.report = Report(items=items, tools={"aur_helper": "yay"})
            window.model.set_items(items)
            window._update_counts()
            window._apply_search("")
            window.show()

            panel = window.panels["all"]
            view = window.views["all"]
            header = view.horizontalHeader()

            for width, height in ((1240, 780), (1024, 700), (880, 560)):
                window.resize(width, height)
                self.app.processEvents()
                self.app.processEvents()
                self.assertGreaterEqual(header.sectionSize(0), 165)
                self.assertLess(panel.splitter.widget(1).minimumSizeHint().width(), 350)

            window.resize(1240, 780)
            self.app.processEvents()
            self.app.processEvents()
            self.assertEqual(panel.current_version.text(), "1.5.9_4515810895593472-1")
            self.assertEqual(panel.new_version.text(), "1.5.11_6132547114106880-1")
            self.assertTrue(panel.version_summary.is_stacked())

            # Al elegir un paquete con versiones cortas vuelve al modo horizontal.
            view.selectRow(2)
            self.app.processEvents()
            self.assertFalse(panel.version_summary.is_stacked())

            # Mostrar la columna de enlaces tampoco debe aplastar NOMBRE.
            window.show_links_action.setChecked(True)
            self.app.processEvents()
            self.app.processEvents()
            self.assertGreaterEqual(header.sectionSize(0), 165)
        finally:
            window.show_links_action.setChecked(False)
            window.tabs.setCurrentIndex(0)
            window.close()

    def test_downgrade_long_version_does_not_crush_package_column(self):
        """Versiones largas en Revertir tampoco deben aplastar PAQUETE ni el panel."""
        from pathlib import Path

        from archupdater.services.downgrade import (
            CachedPackage,
            DowngradeCandidate,
            DowngradeReport,
        )
        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        try:
            candidate = DowngradeCandidate(
                "antigravity-cli",
                "1.5.9_4515810895593472-1",
                [
                    CachedPackage(
                        "antigravity-cli",
                        "1.5.8_3912345678901234-1",
                        "x86_64",
                        Path("/tmp/antigravity-cli-1.5.8_3912345678901234-1-x86_64.pkg.tar.zst"),
                        "yay",
                    )
                ],
            )
            panel = window.downgrade_panel
            panel._on_scan_report(DowngradeReport(candidates=[candidate], cache_files=1))
            window.tabs._animate_pages = False
            window.tabs.setCurrentIndex(3)
            window.resize(880, 560)
            window.show()
            self.app.processEvents()
            self.app.processEvents()

            self.assertGreaterEqual(panel.package_view.horizontalHeader().sectionSize(0), 155)
            self.assertLess(panel.splitter.widget(1).minimumSizeHint().width(), 350)
            self.assertEqual(panel.current_version.text(), "1.5.9_4515810895593472-1")
            self.assertEqual(panel.target_version.text(), "1.5.8_3912345678901234-1")
        finally:
            window.tabs.setCurrentIndex(0)
            window.close()


if __name__ == "__main__":
    unittest.main()
