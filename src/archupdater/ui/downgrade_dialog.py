"""Panel y diálogo para volver a versiones anteriores de la caché local."""

from __future__ import annotations

from PySide6.QtCore import QObject, QSize, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..services.downgrade import (
    CachedPackage,
    DowngradeCandidate,
    DowngradeReport,
    collect_downgrades,
    paru_cache_dir,
    yay_cache_dir,
)
from .table_model import (
    DowngradeFilterProxy,
    DowngradePackageModel,
    DowngradeVersionModel,
)
from .theme import Theme
from .widgets import (
    AppLogo,
    ColumnSpec,
    PulseBar,
    StatusPill,
    UpdateTableView,
    VersionSummaryCard,
    line_icon,
)

# Mantiene vivos los QThread mientras terminan aunque su panel se cierre.
_LIVE_SCANS: dict[QThread, object] = {}


class DowngradeWorker(QObject):
    finished = Signal(object)

    @Slot()
    def run(self) -> None:
        try:
            report = collect_downgrades()
        except Exception as exc:  # pragma: no cover - salvaguarda
            report = DowngradeReport(errors=[f"Error inesperado: {exc}"])
        self.finished.emit(report)


class DowngradePanel(QWidget):
    """Lista todos los paquetes instalados y permite revertir desde la caché."""

    scanFinished = Signal(object)
    downgradeRequested = Signal(object, object)

    def __init__(
        self,
        theme: Theme,
        parent=None,
        initial_name: str = "",
    ):
        super().__init__(parent)
        self.theme = theme
        self._report = DowngradeReport()
        self._busy = False
        self._loaded = False
        self._thread: QThread | None = None
        self._worker: DowngradeWorker | None = None
        self._search = ""
        self._pending_selection = initial_name
        self._external_enabled = True

        self._build_ui()
        self._update_buttons()
        self._update_status()
        self._update_empty_states()

        if initial_name:
            self.set_search(initial_name)

    # ------------------------------------------------------------------
    # Construcción de la interfaz
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(8)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.status_pill = StatusPill(self.theme, self)
        toolbar.addWidget(self.status_pill)
        toolbar.addStretch(1)

        self.rescan_btn = QPushButton("Volver a buscar", self)
        self.rescan_btn.setIcon(line_icon("refresh", self.theme.muted))
        self.rescan_btn.setIconSize(QSize(16, 16))
        self.rescan_btn.setToolTip(
            "Volver a leer pacman -Q y las cachés de pacman, yay y paru"
        )
        self.rescan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rescan_btn.clicked.connect(self.start_scan)
        toolbar.addWidget(self.rescan_btn)
        root.addLayout(toolbar)

        self.busy_bar = PulseBar(self.theme, self)
        self.busy_bar.setVisible(False)
        root.addWidget(self.busy_bar)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        self.splitter = splitter

        # --------------------------------------------------------------
        # Panel izquierdo: paquetes con versiones anteriores en caché.
        # --------------------------------------------------------------
        left = QWidget(splitter)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(2, 2, 2, 2)
        left_layout.setSpacing(4)
        left_title = QLabel("PAQUETES CON VERSIONES ANTERIORES", left)
        left_title.setObjectName("sectionTitle")
        left_layout.addWidget(left_title)

        self.package_model = DowngradePackageModel(parent=self)
        self.package_proxy = DowngradeFilterProxy(self)
        self.package_proxy.setSourceModel(self.package_model)

        self.package_view = UpdateTableView(self.theme, left)
        self.package_view.setModel(self.package_proxy)
        self.package_view.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.package_view.setSortingEnabled(False)
        self.package_view.set_empty_state(
            "Sin datos todavía",
            "Pulsa «Volver a buscar» o F5 para leer la caché",
            icon="search",
        )
        self.package_view.selectionModel().selectionChanged.connect(
            self._on_package_selection
        )
        self.package_view.doubleClicked.connect(lambda _index: self._focus_versions())

        self.package_view.configure_columns(
            {
                0: ColumnSpec(min_width=155, priority=0),
                1: ColumnSpec(min_width=105, preferred_max=160, priority=2),
                2: ColumnSpec(min_width=88, priority=1),
            }
        )
        left_layout.addWidget(self.package_view, 1)
        splitter.addWidget(left)

        # --------------------------------------------------------------
        # Panel derecho: detalle del paquete y versiones anteriores.
        # --------------------------------------------------------------
        right = QFrame(splitter)
        right.setObjectName("downgradeSidePanel")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(12, 12, 12, 12)
        right_layout.setSpacing(8)

        self.package_name = QLabel("Selecciona un paquete", right)
        self.package_name.setObjectName("downgradePackageName")
        self.package_name.setWordWrap(True)
        right_layout.addWidget(self.package_name)

        self.version_summary = VersionSummaryCard(
            "VERSIÓN ACTUAL",
            "REVERTIR A",
            "versionCurrent",
            "versionTarget",
            right,
            min_parent_height_for_stack=330,
        )
        self.current_version = self.version_summary.left_label
        self.target_version = self.version_summary.right_label
        right_layout.addWidget(self.version_summary)

        versions_title = QLabel("VERSIONES ANTERIORES EN CACHÉ", right)
        versions_title.setObjectName("sectionTitle")
        right_layout.addWidget(versions_title)

        self.version_model = DowngradeVersionModel(parent=self)
        self.version_view = UpdateTableView(self.theme, right)
        self.version_view.setModel(self.version_model)
        self.version_view.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.version_view.setSortingEnabled(False)
        self.version_view.set_empty_state(
            "Selecciona un paquete",
            "Elige un paquete de la lista para ver sus versiones anteriores",
            icon="search",
        )
        self.version_view.selectionModel().selectionChanged.connect(
            self._on_version_selection
        )
        self.version_view.doubleClicked.connect(
            lambda _index: self._request_downgrade()
        )

        self.version_view.configure_columns(
            {
                0: ColumnSpec(min_width=130, priority=0),
                1: ColumnSpec(min_width=86, priority=2),
                2: ColumnSpec(min_width=64, priority=2),
                3: ColumnSpec(min_width=72, priority=2),
                4: ColumnSpec(min_width=110, priority=1),
            }
        )
        right_layout.addWidget(self.version_view, 1)

        hint = QLabel(
            "Solo se muestran versiones anteriores a la instalada.",
            right,
        )
        hint.setObjectName("hintText")
        hint.setWordWrap(True)
        right_layout.addWidget(hint)

        self.downgrade_btn = QPushButton("Revertir a esta versión", right)
        self.downgrade_btn.setProperty("variant", "primary")
        self.downgrade_btn.setIcon(line_icon("downgrade", self.theme.on_accent))
        self.downgrade_btn.setIconSize(QSize(16, 16))
        self.downgrade_btn.setToolTip(
            "Ejecuta sudo pacman -U con el paquete seleccionado"
        )
        self.downgrade_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.downgrade_btn.clicked.connect(self._request_downgrade)
        self.downgrade_btn.setDefault(True)
        right_layout.addWidget(self.downgrade_btn)

        splitter.addWidget(right)
        splitter.setSizes([420, 480])
        root.addWidget(splitter, 1)

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------
    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.status_pill.set_theme(theme)
        self.rescan_btn.setIcon(line_icon("refresh", theme.muted))
        self.busy_bar.set_theme(theme)
        self.package_view.set_theme(theme)
        self.version_view.set_theme(theme)
        self.downgrade_btn.setIcon(line_icon("downgrade", theme.on_accent))
        self.update()

    def report(self) -> DowngradeReport:
        return self._report

    def is_busy(self) -> bool:
        return self._busy

    def set_external_enabled(self, enabled: bool) -> None:
        """Permite a la ventana principal bloquear la acción durante upgrades."""
        self._external_enabled = bool(enabled)
        self._update_buttons()

    def set_search(self, text: str) -> None:
        self._search = text.strip()
        self.package_proxy.set_search(text)
        if self.package_proxy.rowCount() == 0:
            self.version_model.set_candidate(None)
            self._clear_side_panel()
        elif not self.package_view.selectionModel().selectedRows():
            self.package_view.selectRow(0)
        self._update_buttons()
        self._update_empty_states()

    def select_package(self, name: str) -> bool:
        """Selecciona y muestra un paquete por nombre cuando ya está cargado."""
        self._pending_selection = name
        if not name:
            return False
        for row in range(self.package_proxy.rowCount()):
            index = self.package_proxy.index(row, 0)
            candidate = index.data(Qt.ItemDataRole.UserRole)
            if candidate is not None and candidate.name == name:
                self.package_view.selectRow(row)
                self.package_view.scrollTo(
                    index, QAbstractItemView.ScrollHint.PositionAtCenter
                )
                self._pending_selection = ""
                return True
        return False

    def ensure_loaded(self) -> None:
        if not self._loaded and not self._busy:
            self.start_scan()

    def focus_packages(self) -> None:
        self.package_view.setFocus()

    def selected_downgrade(self) -> tuple[DowngradeCandidate, CachedPackage] | None:
        candidate = self._current_candidate()
        package = self._current_package()
        if candidate is None or package is None:
            return None
        return candidate, package

    # ------------------------------------------------------------------
    # Búsqueda en caché
    # ------------------------------------------------------------------
    def start_scan(self) -> None:
        if self._busy:
            return
        current = self._current_candidate()
        if current is not None:
            self._pending_selection = current.name

        self._busy = True
        self._report = DowngradeReport()
        self.package_model.set_candidates([])
        self.version_model.set_candidate(None)
        self._clear_side_panel()
        self.busy_bar.setVisible(True)
        self.busy_bar.start()
        self.rescan_btn.setEnabled(False)
        self._update_status()
        self._update_buttons()
        self._update_empty_states()

        thread = QThread()
        worker = DowngradeWorker()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_scan_report)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(lambda: _LIVE_SCANS.pop(thread, None))
        _LIVE_SCANS[thread] = worker

        self._thread = thread
        self._worker = worker
        thread.start()

    def stop_scan(self) -> None:
        """Desconecta la entrega de resultados si el panel se está cerrando."""
        thread = self._thread
        worker = self._worker
        self._thread = None
        self._worker = None
        if thread is not None and thread.isRunning() and worker is not None:
            try:
                worker.finished.disconnect(self._on_scan_report)
            except (RuntimeError, TypeError):
                pass
        if self._busy:
            self._busy = False
            self.busy_bar.stop()
            self.busy_bar.setVisible(False)
            self.rescan_btn.setEnabled(True)

    @Slot(object)
    def _on_scan_report(self, report: DowngradeReport) -> None:
        self._busy = False
        self._loaded = True
        self._thread = None
        self._worker = None
        self._report = report
        self.busy_bar.stop()
        self.busy_bar.setVisible(False)
        self.rescan_btn.setEnabled(True)

        self.package_model.set_candidates(report.candidates)
        self.package_proxy.set_search(self._search)

        if self._pending_selection:
            name = self._pending_selection
            self._pending_selection = ""
            if not self.select_package(name):
                self._pending_selection = name
        elif self.package_proxy.rowCount() > 0:
            self.package_view.selectRow(0)
        else:
            self.version_model.set_candidate(None)
            self._clear_side_panel()

        self._update_status()
        self._update_empty_states()
        self._update_buttons()
        self.scanFinished.emit(report)

    def _set_scanning_status(self) -> None:
        self.status_pill.set_status("Leyendo la caché…", "accent")
        self.status_pill.setToolTip(
            "Caché de pacman: /var/cache/pacman/pkg\n"
            f"Caché de yay: {yay_cache_dir()}\n"
            f"Caché de paru: {paru_cache_dir()}"
        )

    # ------------------------------------------------------------------
    # Selección y estado
    # ------------------------------------------------------------------
    def _current_candidate(self) -> DowngradeCandidate | None:
        selection = self.package_view.selectionModel()
        if selection is None:
            return None
        rows = selection.selectedRows()
        if not rows:
            return None
        return rows[0].data(Qt.ItemDataRole.UserRole)

    def _current_package(self) -> CachedPackage | None:
        selection = self.version_view.selectionModel()
        if selection is None:
            return None
        rows = selection.selectedRows()
        if not rows:
            return None
        return rows[0].data(Qt.ItemDataRole.UserRole)

    def _on_package_selection(self, *_args) -> None:
        candidate = self._current_candidate()
        self.version_model.set_candidate(candidate)
        if candidate is not None and self.version_model.rowCount() > 0:
            self.version_view.selectRow(0)
        else:
            self.version_view.clearSelection()
        self._update_side_panel()
        self._update_buttons()
        self._update_empty_states()

    def _on_version_selection(self, *_args) -> None:
        self._update_side_panel()
        self._update_buttons()
        self._update_empty_states()

    def _update_side_panel(self) -> None:
        candidate = self._current_candidate()
        package = self._current_package()
        if candidate is None:
            self.package_name.setText("Selecciona un paquete")
            self.version_summary.set_versions("—", "—")
            return
        self.package_name.setText(candidate.name)
        self.version_summary.set_versions(
            candidate.installed,
            package.version if package is not None else "—",
        )

    def _clear_side_panel(self) -> None:
        self.package_name.setText("Selecciona un paquete")
        self.version_summary.set_versions("—", "—")

    def _focus_versions(self) -> None:
        if self.version_model.rowCount() == 0:
            return
        if not self.version_view.selectionModel().selectedRows():
            self.version_view.selectRow(0)
        self.version_view.setFocus()

    def _request_downgrade(self) -> None:
        if self._busy or not self._external_enabled:
            return
        selection = self.selected_downgrade()
        if selection is None:
            return
        self.downgradeRequested.emit(selection[0], selection[1])

    def _update_buttons(self, *_args) -> None:
        self.downgrade_btn.setEnabled(
            not self._busy
            and self._external_enabled
            and self.selected_downgrade() is not None
        )

    def _update_status(self) -> None:
        report = self._report

        if self._busy:
            self._set_scanning_status()
            return

        if not self._loaded:
            self.status_pill.set_status("Sin datos todavía", "muted")
        elif report.errors and report.total == 0:
            self.status_pill.set_status("Revisa los avisos", "warning")
        elif report.total == 0:
            self.status_pill.set_status("Sin versiones anteriores", "success")
        else:
            plural = "paquete" if report.total == 1 else "paquetes"
            versions = "versión" if report.version_count == 1 else "versiones"
            self.status_pill.set_status(
                f"{report.total} {plural} · {report.version_count} {versions}",
                "accent",
            )

        lines = [
            f"Paquetes con versiones anteriores: {report.total}",
            f"Versiones encontradas: {report.version_count}",
            f"Paquetes leídos de la caché: {report.cache_files}",
            "Caché de pacman: /var/cache/pacman/pkg",
            f"Caché de yay: {yay_cache_dir()}",
            f"Caché de paru: {paru_cache_dir()}",
        ]
        if report.errors:
            lines.append("")
            lines.append("Avisos:")
            lines.extend(report.errors)
        self.status_pill.setToolTip("\n".join(lines))

    def _update_empty_states(self) -> None:
        search = self._search.strip()

        if self._busy:
            self.package_view.set_empty_state(
                "Leyendo la caché…",
                "Buscando paquetes en /var/cache/pacman/pkg, ~/.cache/yay y ~/.cache/paru",
                icon="busy",
            )
            self.version_view.set_empty_state(
                "Esperando resultados",
                "La lista se actualizará al terminar la búsqueda",
                icon="busy",
            )
            return

        if self.package_proxy.rowCount() == 0:
            if search and self._report.total:
                self.package_view.set_empty_state(
                    "Sin resultados",
                    f"No hay paquetes que coincidan con «{search}»",
                    icon="search",
                )
            elif self._report.errors and self._report.total == 0:
                self.package_view.set_empty_state(
                    "No se pudo leer la caché",
                    "Revisa los avisos en el estado del panel",
                    icon="search",
                )
            elif not self._loaded:
                self.package_view.set_empty_state(
                    "Sin datos todavía",
                    "Pulsa «Volver a buscar» o F5 para leer la caché",
                    icon="search",
                )
            else:
                self.package_view.set_empty_state(
                    "Sin versiones anteriores",
                    "La caché no contiene versiones más antiguas de tus paquetes",
                    icon="check",
                )
        else:
            self.package_view.set_empty_state("", "")

        if self.version_model.rowCount() == 0:
            if self._current_candidate() is None:
                self.version_view.set_empty_state(
                    "Selecciona un paquete",
                    "Elige un paquete de la lista para ver sus versiones anteriores",
                    icon="search",
                )
            else:
                self.version_view.set_empty_state(
                    "Sin versiones anteriores",
                    "Este paquete no tiene versiones más antiguas en la caché",
                    icon="check",
                )
        else:
            self.version_view.set_empty_state("", "")


class DowngradeDialog(QDialog):
    """Diálogo compatible que reutiliza el panel de reversión."""

    scanFinished = Signal(object)

    def __init__(
        self,
        theme: Theme,
        parent=None,
        initial_name: str = "",
        auto_scan: bool = True,
    ):
        super().__init__(parent)
        self.theme = theme
        self.setObjectName("arch-updater")
        self.setWindowTitle("Downgrade desde la caché")
        self.setMinimumSize(760, 540)
        self.resize(920, 650)

        self._initial_name = initial_name
        self._build_ui()
        self._expose_panel()
        if initial_name:
            self.search.setText(initial_name)

        if auto_scan:
            QTimer.singleShot(0, self.start_scan)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 12, 18, 12)
        root.setSpacing(10)

        header = QWidget(self)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(12)

        self.app_logo = AppLogo(self.theme, 40, header)
        header_layout.addWidget(self.app_logo)

        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(1)
        title = QLabel("Downgrade", header)
        title.setObjectName("appTitle")
        subtitle = QLabel(
            "Vuelve a una versión anterior desde la caché de pacman, yay o paru",
            header,
        )
        subtitle.setObjectName("appSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header_layout.addLayout(titles)
        header_layout.addStretch(1)
        root.addWidget(header)

        self.search = QLineEdit(self)
        self.search.setPlaceholderText("Buscar paquete o versión…")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(240)
        self._search_icon_action = self.search.addAction(
            line_icon("search", self.theme.muted),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        root.addWidget(self.search)

        self.panel = DowngradePanel(
            self.theme,
            self,
            initial_name=self._initial_name,
        )
        self.panel.scanFinished.connect(self.scanFinished.emit)
        self.panel.downgradeRequested.connect(self._on_downgrade_requested)
        root.addWidget(self.panel, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        hint = QLabel(
            "Solo se muestran versiones anteriores a la instalada.",
            self,
        )
        hint.setObjectName("hintText")
        footer.addWidget(hint, 1)

        self.close_btn = QPushButton("Cerrar", self)
        self.close_btn.setProperty("variant", "ghost")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.reject)
        footer.addWidget(self.close_btn)
        root.addLayout(footer)

        self.search.textChanged.connect(self.panel.set_search)

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.app_logo.set_theme(theme)
        self._search_icon_action.setIcon(line_icon("search", theme.muted))
        self.panel.set_theme(theme)
        self.update()

    def _expose_panel(self) -> None:
        """Mantiene los atributos que usaba el diálogo antiguo."""
        self.package_model = self.panel.package_model
        self.package_proxy = self.panel.package_proxy
        self.package_view = self.panel.package_view
        self.version_model = self.panel.version_model
        self.version_view = self.panel.version_view
        self.status_pill = self.panel.status_pill
        self.rescan_btn = self.panel.rescan_btn
        self.busy_bar = self.panel.busy_bar
        self.downgrade_btn = self.panel.downgrade_btn

    # ------------------------------------------------------------------
    # Compatibilidad con la API anterior
    # ------------------------------------------------------------------
    def start_scan(self) -> None:
        self.panel.start_scan()

    def _on_scan_report(self, report: DowngradeReport) -> None:
        self.panel._on_scan_report(report)

    def _apply_search(self, text: str) -> None:
        self.panel.set_search(text)

    def selected_downgrade(self) -> tuple[DowngradeCandidate, CachedPackage] | None:
        return self.panel.selected_downgrade()

    def _current_candidate(self) -> DowngradeCandidate | None:
        return self.panel._current_candidate()

    def _current_package(self) -> CachedPackage | None:
        return self.panel._current_package()

    def _on_downgrade_requested(self, *_args) -> None:
        self.accept()

    def done(self, result: int) -> None:
        self.panel.stop_scan()
        super().done(result)
