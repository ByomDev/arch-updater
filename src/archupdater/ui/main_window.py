"""Ventana principal del actualizador."""

from __future__ import annotations

import shlex
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import (
    QItemSelectionModel,
    QObject,
    QPoint,
    QSettings,
    QSize,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..services.checker import Report, collect_updates
from ..services.downgrade import (
    CachedPackage,
    DowngradeCandidate,
    build_downgrade_command,
)
from ..services.holds import HoldsStore
from ..services.status import read_status, write_status
from ..services.upgrade import (
    build_aur_command,
    build_repo_command,
    detect_aur_helper,
    launch_in_terminal,
    prepare_marker,
    preview,
)
from .downgrade_dialog import DowngradePanel
from .table_model import UpdateFilterProxy, UpdateTableModel
from .terminal import EmbeddedTerminal
from .theme import Theme, ThemeWatcher, detect_theme, ensure_theme
from .widgets import (
    AnimatedTabWidget,
    AppLogo,
    ColumnSpec,
    PulseBar,
    StatusPill,
    TerminalDrawer,
    UpdateTabPanel,
    line_icon,
)

TAB_KEYS = ("all", "repo", "aur", "downgrade")
TAB_LABELS = ("Todo", "Pacman", "AUR", "Revertir")


class FetchWorker(QObject):
    finished = Signal(object)

    def __init__(self, holds: set[str]):
        super().__init__()
        self._holds = set(holds)

    @Slot()
    def run(self) -> None:
        try:
            report = collect_updates(self._holds)
        except Exception as exc:  # pragma: no cover - salvaguarda
            report = Report(errors=[f"Error inesperado: {exc}"])
        self.finished.emit(report)


class MainWindow(QMainWindow):
    def __init__(
        self,
        auto_refresh: bool = True,
        start_terminal: bool = True,
        theme: Theme | None = None,
        watch_theme: bool = True,
    ):
        super().__init__()
        self.setObjectName("arch-updater")
        self.setWindowTitle("Actualizador de Arch")
        self.setWindowIcon(QIcon.fromTheme("system-software-update"))
        self.setMinimumSize(880, 560)

        self.theme = theme or detect_theme()
        app = QApplication.instance()
        if app is not None and not app.styleSheet():
            ensure_theme(app, self.theme)

        self.settings = QSettings("arch-updater", "arch-updater")
        self.holds = HoldsStore()
        self.model = UpdateTableModel()
        self.proxies: dict[str, UpdateFilterProxy] = {}
        self.views: dict[str, QTableView] = {}
        self.panels: dict[str, UpdateTabPanel] = {}
        self.report = Report()

        self._busy = False
        self._thread: QThread | None = None
        self._worker: FetchWorker | None = None
        self._marker: Path | None = None
        self._marker_timer: QTimer | None = None
        self._marker_callback: Callable[[int], None] | None = None
        self._pending_downgrade: tuple[str, str, str] | None = None
        self._upgrade_running = False
        self._auto_refresh = auto_refresh
        self._start_terminal = start_terminal

        self._build_ui()
        self._build_actions()
        self._restore_state()
        self._update_counts()
        self._update_buttons()

        self._theme_watcher: ThemeWatcher | None = None
        if watch_theme:
            self._theme_watcher = ThemeWatcher(current_theme=self.theme, parent=self)
            self._theme_watcher.themeChanged.connect(self.apply_theme)

        if start_terminal:
            QTimer.singleShot(0, self._start_shell)
        else:
            self.terminal_drawer.setCurrentIndex(0)
            self._sync_terminal_actions()
            self.terminal.setPlainText(
                "Terminal desactivado en este modo (pruebas).\n"
            )
            self.log_text.setPlainText(
                "Logs desactivados en este modo (pruebas).\n"
            )

        if auto_refresh:
            self._load_cached_report()
            QTimer.singleShot(200, self.refresh)

    # ------------------------------------------------------------------
    # Construcción de la interfaz
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("central")
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 12, 18, 10)
        root.setSpacing(10)

        # Cabecera: logo, título y estado general.
        header = QWidget(self)
        header.setObjectName("header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(12)

        self.app_logo = AppLogo(self.theme, 42, header)
        header_layout.addWidget(self.app_logo)

        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(1)
        title = QLabel("Actualizador de Arch", header)
        title.setObjectName("appTitle")
        subtitle = QLabel("Repos oficiales y AUR en un solo lugar", header)
        subtitle.setObjectName("appSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header_layout.addLayout(titles)
        header_layout.addStretch(1)

        self.status_pill = StatusPill(self.theme, header)
        header_layout.addWidget(self.status_pill)

        self.refresh_btn = QPushButton("Buscar actualizaciones", header)
        self.refresh_btn.setProperty("variant", "ghost")
        self.refresh_btn.setIcon(line_icon("refresh", self.theme.muted))
        self.refresh_btn.setIconSize(QSize(16, 16))
        self.refresh_btn.setToolTip("Buscar actualizaciones (F5)")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.refresh)
        header_layout.addWidget(self.refresh_btn)

        # Menú compacto: sustituye a la barra superior de menús.
        self.menu_btn = QPushButton(header)
        self.menu_btn.setProperty("variant", "ghost")
        self.menu_btn.setIcon(line_icon("menu", self.theme.muted))
        self.menu_btn.setIconSize(QSize(18, 18))
        self.menu_btn.setFixedSize(36, 36)
        self.menu_btn.setToolTip("Menú")
        self.menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        header_layout.addWidget(self.menu_btn)
        root.addWidget(header)

        # Barra de acciones: búsqueda, paquetes en espera y actualizaciones.
        bar = QHBoxLayout()
        bar.setSpacing(8)

        self.search = QLineEdit(self)
        self.search.setPlaceholderText("Buscar paquete…  (Ctrl+F)")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(240)
        self._search_icon_action = self.search.addAction(
            line_icon("search", self.theme.muted),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self.search.textChanged.connect(self._apply_search)
        bar.addWidget(self.search, 1)

        self.hold_btn = QPushButton("Mantener", self)
        self.hold_btn.setIcon(line_icon("lock", self.theme.muted))
        self.hold_btn.setIconSize(QSize(16, 16))
        self.hold_btn.setToolTip("No actualizar los paquetes seleccionados hasta que los liberes")
        self.hold_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hold_btn.clicked.connect(lambda: self._set_held(True))
        bar.addWidget(self.hold_btn)

        self.release_btn = QPushButton("Liberar", self)
        self.release_btn.setIcon(line_icon("unlock", self.theme.muted))
        self.release_btn.setIconSize(QSize(16, 16))
        self.release_btn.setToolTip("Volver a permitir la actualización de los paquetes seleccionados")
        self.release_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.release_btn.clicked.connect(lambda: self._set_held(False))
        bar.addWidget(self.release_btn)

        separator = QFrame(self)
        separator.setObjectName("toolbarSeparator")
        separator.setFixedSize(1, 24)
        bar.addWidget(separator)

        self.update_repo_btn = QPushButton("Actualizar repos", self)
        self.update_repo_btn.setProperty("variant", "primary")
        self.update_repo_btn.setIcon(line_icon("update", self.theme.on_accent))
        self.update_repo_btn.setIconSize(QSize(16, 16))
        self.update_repo_btn.setToolTip(
            "Ejecuta sudo pacman -Syu respetando los paquetes en espera"
        )
        self.update_repo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_repo_btn.clicked.connect(self._upgrade_repos)
        bar.addWidget(self.update_repo_btn)

        self.update_aur_btn = QPushButton("Actualizar AUR", self)
        self.update_aur_btn.setProperty("variant", "tonal")
        self.update_aur_btn.setIcon(line_icon("update", self.theme.accent_text))
        self.update_aur_btn.setIconSize(QSize(16, 16))
        self.update_aur_btn.setToolTip("Actualiza solo paquetes de AUR con yay/paru")
        self.update_aur_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_aur_btn.clicked.connect(self._upgrade_aur)
        bar.addWidget(self.update_aur_btn)

        root.addLayout(bar)

        # Área de contenido: tabla y cajón de terminal comparten el espacio.
        self.content_area = QWidget(self)
        self.content_area.setObjectName("contentArea")
        content_layout = QVBoxLayout(self.content_area)
        content_layout.setContentsMargins(
            0, 0, 0, TerminalDrawer.BAR_HEIGHT + 10
        )
        content_layout.setSpacing(10)

        self.busy_bar = PulseBar(self.theme, self.content_area)
        self.busy_bar.setVisible(False)
        content_layout.addWidget(self.busy_bar)

        # Aviso si falta checkupdates (pacman-contrib).
        self.notice = QFrame(self.content_area)
        self.notice.setObjectName("notice")
        notice_layout = QHBoxLayout(self.notice)
        notice_layout.setContentsMargins(12, 8, 12, 8)
        notice_layout.setSpacing(8)
        notice_icon = QLabel("⚠", self.notice)
        notice_icon.setObjectName("noticeIcon")
        self.notice_label = QLabel(
            "Falta 'checkupdates' (paquete pacman-contrib). "
            "La app usará 'pacman -Qu' y podría no ver todas las actualizaciones.",
            self.notice,
        )
        self.notice_label.setObjectName("noticeLabel")
        self.notice_label.setWordWrap(True)
        self.notice_btn = QPushButton("Instalar pacman-contrib", self.notice)
        self.notice_btn.setProperty("variant", "warning")
        self.notice_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.notice_btn.clicked.connect(self._install_contrib)
        notice_layout.addWidget(notice_icon)
        notice_layout.addWidget(self.notice_label, 1)
        notice_layout.addWidget(self.notice_btn)
        self.notice.setVisible(False)
        content_layout.addWidget(self.notice)

        self.tabs = AnimatedTabWidget(
            self.theme, animate_pages=True, compact=False, parent=self.content_area
        )

        section_titles = {
            "all": "PAQUETES POR ACTUALIZAR",
            "repo": "REPOSITORIOS OFICIALES (PACMAN)",
            "aur": "ARCH USER REPOSITORY (AUR)",
        }
        self._show_links = False
        for key, label in zip(TAB_KEYS[:3], TAB_LABELS[:3]):
            panel = UpdateTabPanel(
                self.theme,
                section_title=section_titles[key],
                parent=self.tabs,
            )
            view = panel.view
            proxy = UpdateFilterProxy(None if key == "all" else key, self)
            proxy.setSourceModel(self.model)
            view.setModel(proxy)
            view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
            view.doubleClicked.connect(self._open_page)
            view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            view.customContextMenuRequested.connect(
                lambda position, current_view=view: self._context_menu(current_view, position)
            )
            view.selectionModel().selectionChanged.connect(self._update_buttons)
            view.selectionModel().selectionChanged.connect(panel.update_details)
            panel.holdToggleRequested.connect(
                lambda item, held: self._set_held_for([item], held)
            )
            panel.revertRequested.connect(self._open_downgrade)
            panel.openUrlRequested.connect(
                lambda url: QDesktopServices.openUrl(QUrl(url))
            )
            view.setColumnHidden(1, True)
            view.set_empty_state(
                "Sin datos todavía",
                "Pulsa «Buscar actualizaciones» para empezar",
                icon="search",
            )

            view.configure_columns(
                {
                    0: ColumnSpec(min_width=165, priority=0),
                    1: ColumnSpec(min_width=140, preferred_max=220, priority=3),
                    2: ColumnSpec(min_width=115, preferred_max=165, priority=2),
                    3: ColumnSpec(min_width=115, preferred_max=165, priority=2),
                    4: ColumnSpec(min_width=72, priority=1),
                    5: ColumnSpec(min_width=84, priority=1),
                }
            )

            self.panels[key] = panel
            self.proxies[key] = proxy
            self.views[key] = view
            self.tabs.addTab(panel, label)

        self.downgrade_panel = DowngradePanel(self.theme, self.tabs)
        self.downgrade_panel.scanFinished.connect(self._on_downgrade_scan)
        self.downgrade_panel.downgradeRequested.connect(self._downgrade)
        self.tabs.addTab(self.downgrade_panel, TAB_LABELS[3])
        self.tabs.currentChanged.connect(self._on_tab_changed)

        content_layout.addWidget(self.tabs, 1)

        # Panel inferior: Logs y terminal embebido, oculto tras una barra.
        self.terminal_drawer = TerminalDrawer(self.theme, self.content_area)
        self.terminal_drawer.raise_()

        self.log_text = QPlainTextEdit(self.terminal_drawer)
        self.log_text.setObjectName("logText")
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumBlockCount(5000)
        self.log_text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.log_text.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.log_text.document().setDocumentMargin(6)
        log_font = self.log_text.font()
        log_font.setFamily("monospace")
        self.log_text.setFont(log_font)
        self.log_text.setMinimumHeight(100)
        self.terminal_drawer.addTab(self.log_text, "Logs")

        self.terminal = EmbeddedTerminal(
            parent=self.terminal_drawer,
            border_color=self.theme.border,
        )
        self.terminal.setMinimumHeight(120)
        self.terminal.shell_exited.connect(self._on_shell_exited)
        self.terminal_drawer.addTab(self.terminal, "Terminal")

        root.addWidget(self.content_area, 1)
        self.setCentralWidget(central)

        status = self.statusBar()
        status.setSizeGripEnabled(False)
        status.setFixedHeight(30)
        self.status_label = QLabel("Listo", status)
        self.status_label.setObjectName("statusText")
        self.counts_label = QLabel("", status)
        self.counts_label.setObjectName("countsText")
        status.addWidget(self.status_label, 1)
        status.addPermanentWidget(self.counts_label)

    def _build_actions(self) -> None:
        self.refresh_action = QAction(line_icon("refresh", self.theme.muted), "Refrescar", self)
        self.refresh_action.setShortcut(QKeySequence("F5"))
        self.refresh_action.triggered.connect(self.refresh)

        self.quit_action = QAction("Salir", self)
        self.quit_action.setShortcut(QKeySequence("Ctrl+Q"))
        self.quit_action.triggered.connect(self.close)

        self.hold_action = QAction(line_icon("lock", self.theme.muted), "Mantener seleccionados", self)
        self.hold_action.setShortcut(QKeySequence("Ctrl+H"))
        self.hold_action.triggered.connect(lambda: self._set_held(True))

        self.unhold_action = QAction(
            line_icon("unlock", self.theme.muted), "Liberar seleccionados", self
        )
        self.unhold_action.setShortcut(QKeySequence("Ctrl+Shift+H"))
        self.unhold_action.triggered.connect(lambda: self._set_held(False))

        self.upgrade_repo_action = QAction("Actualizar repositorios", self)
        self.upgrade_repo_action.setShortcut(QKeySequence("Ctrl+R"))
        self.upgrade_repo_action.triggered.connect(self._upgrade_repos)

        self.upgrade_aur_action = QAction("Actualizar AUR", self)
        self.upgrade_aur_action.setShortcut(QKeySequence("Ctrl+Shift+R"))
        self.upgrade_aur_action.triggered.connect(self._upgrade_aur)

        self.install_contrib_action = QAction("Instalar pacman-contrib…", self)
        self.install_contrib_action.triggered.connect(self._install_contrib)

        self.find_action = QAction("Buscar", self)
        self.find_action.setShortcut(QKeySequence("Ctrl+F"))
        self.find_action.triggered.connect(self._focus_search)

        self.show_links_action = QAction("Mostrar columna de enlaces", self)
        self.show_links_action.setCheckable(True)
        self.show_links_action.toggled.connect(self._toggle_links)

        self.tab_actions = []
        for index, label in enumerate(TAB_LABELS):
            action = QAction(f"Ir a {label}", self)
            action.setShortcut(QKeySequence(f"Ctrl+{index + 1}"))
            action.triggered.connect(
                lambda checked=False, target=index: self.tabs.setCurrentIndex(target)
            )
            self.tab_actions.append(action)

        self.logs_action = QAction("Mostrar logs", self)
        self.logs_action.setCheckable(True)
        self.logs_action.triggered.connect(self._show_logs)

        self.terminal_action = QAction("Mostrar terminal", self)
        self.terminal_action.setCheckable(True)
        self.terminal_action.triggered.connect(self._show_terminal)

        self.toggle_terminal_action = QAction("Abrir/ocultar terminal", self)
        self.toggle_terminal_action.triggered.connect(self.terminal_drawer.toggle)

        self.restart_terminal_action = QAction("Reiniciar terminal", self)
        self.restart_terminal_action.setShortcut(QKeySequence("Ctrl+Shift+T"))
        self.restart_terminal_action.triggered.connect(self._restart_terminal)

        self.terminal_drawer.currentChanged.connect(self._on_drawer_tab_changed)
        self.terminal_drawer.expandedChanged.connect(self._on_drawer_expanded)
        self._sync_terminal_actions()

        self.about_action = QAction("Acerca de", self)
        self.about_action.triggered.connect(self._about)

        # Menú desplegable en la cabecera: la app no muestra barra de menús.
        self.app_menu = QMenu(self)
        self.app_menu.addAction(self.refresh_action)
        self.app_menu.addAction(self.find_action)
        self.app_menu.addAction(self.show_links_action)
        self.app_menu.addSeparator()

        packages_menu = self.app_menu.addMenu("Paquetes")
        packages_menu.addAction(self.hold_action)
        packages_menu.addAction(self.unhold_action)
        packages_menu.addSeparator()
        packages_menu.addAction(self.upgrade_repo_action)
        packages_menu.addAction(self.upgrade_aur_action)
        packages_menu.addSeparator()
        packages_menu.addAction(self.install_contrib_action)

        view_menu = self.app_menu.addMenu("Ver")
        for action in self.tab_actions:
            view_menu.addAction(action)
        view_menu.addSeparator()
        view_menu.addAction(self.toggle_terminal_action)
        view_menu.addAction(self.logs_action)
        view_menu.addAction(self.terminal_action)
        view_menu.addAction(self.restart_terminal_action)

        self.app_menu.addSeparator()
        self.app_menu.addAction(self.about_action)
        self.app_menu.addAction(self.quit_action)

        # Las acciones viven en un menú emergente, no en una barra de menús.
        # Añadirlas a la ventana mantiene activos sus atajos de teclado.
        for action in (
            self.refresh_action,
            self.quit_action,
            self.hold_action,
            self.unhold_action,
            self.upgrade_repo_action,
            self.upgrade_aur_action,
            self.find_action,
            *self.tab_actions,
            self.restart_terminal_action,
        ):
            self.addAction(action)

        self.menu_btn.clicked.connect(self._show_app_menu)

    @Slot(object)
    def apply_theme(self, theme: Theme) -> None:
        """Aplica un tema nuevo en vivo a la ventana y a todos sus widgets."""
        self.theme = theme
        if self._theme_watcher is not None:
            self._theme_watcher.set_current_theme(theme)

        app = QApplication.instance()
        if app is not None:
            ensure_theme(app, theme)

        self.app_logo.set_theme(theme)
        self.status_pill.set_theme(theme)
        self.refresh_btn.setIcon(line_icon("refresh", theme.muted))
        self.menu_btn.setIcon(line_icon("menu", theme.muted))
        self._search_icon_action.setIcon(line_icon("search", theme.muted))
        self.hold_btn.setIcon(line_icon("lock", theme.muted))
        self.release_btn.setIcon(line_icon("unlock", theme.muted))
        self.update_repo_btn.setIcon(line_icon("update", theme.on_accent))
        self.update_aur_btn.setIcon(line_icon("update", theme.accent_text))
        self.refresh_action.setIcon(line_icon("refresh", theme.muted))
        self.hold_action.setIcon(line_icon("lock", theme.muted))
        self.unhold_action.setIcon(line_icon("unlock", theme.muted))
        self.busy_bar.set_theme(theme)
        self.tabs.set_theme(theme)
        for panel in self.panels.values():
            panel.set_theme(theme)
        self.downgrade_panel.set_theme(theme)
        self.terminal_drawer.set_theme(theme)
        self.terminal.set_border_color(theme.border)
        self.update()

    def _show_app_menu(self) -> None:
        """Abre el menú bajo el botón de la cabecera."""
        point = self.menu_btn.mapToGlobal(
            QPoint(0, self.menu_btn.height() + 4)
        )
        self.app_menu.exec(point)

    def _restore_state(self) -> None:
        geometry = self.settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            self.resize(1240, 780)

        show_links = self.settings.value("show-links", False, type=bool)
        self.show_links_action.setChecked(show_links)
        self._apply_links_visibility(show_links)

        tab = self.settings.value("tab", 0, type=int)
        if 0 <= tab < self.tabs.count():
            self.tabs.setCurrentIndex(tab)

    # ------------------------------------------------------------------
    # Datos
    # ------------------------------------------------------------------
    def _load_cached_report(self) -> None:
        """Muestra de inmediato el último estado guardado mientras refresca."""
        cached = read_status()
        if cached is None:
            return
        current_holds = self.holds.load()
        for item in cached.items:
            item.held = item.name in current_holds
        self.report = cached
        self.model.set_items(cached.items)
        self._update_counts()
        self._apply_search(self.search.text())
        self._update_buttons()
        timestamp = time.strftime("%H:%M:%S", time.localtime(cached.generated_at))
        self.status_label.setText(f"Última comprobación: {timestamp}")
        self._log(
            f"Estado en caché cargado ({cached.total} actualizaciones de las {timestamp})."
        )

    def refresh(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.status_label.setText("Buscando actualizaciones…")
        self._log("Consultando repos oficiales y AUR…")
        current_tab = self.tabs.currentIndex()
        if (
            (0 <= current_tab < len(TAB_KEYS) and TAB_KEYS[current_tab] == "downgrade")
            or getattr(self.downgrade_panel, "_loaded", False)
        ):
            self.downgrade_panel.start_scan()

        thread = QThread(self)
        worker = FetchWorker(self.holds.load())
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_report)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._on_thread_finished)

        self._thread = thread
        self._worker = worker
        thread.start()

    @Slot(object)
    def _on_report(self, report: Report) -> None:
        self.report = report
        # Reaplicar los holds actuales por si cambiaron durante la consulta.
        current_holds = self.holds.load()
        for item in report.items:
            item.held = item.name in current_holds
        self.model.set_items(report.items)
        self._update_counts()
        self._apply_search(self.search.text())

        self._log(
            f"{report.total} actualizaciones: {report.repo_count} repos, "
            f"{report.aur_count} AUR, {report.held_count} en espera."
        )
        for warning in report.errors:
            self._log("aviso: " + warning)

        self.notice.setVisible(not bool(report.tools.get("checkupdates")))

        timestamp = time.strftime("%H:%M:%S", time.localtime(report.generated_at))
        if report.errors:
            self.status_label.setText("Aviso: " + report.errors[0])
        else:
            self.status_label.setText(f"Última comprobación: {timestamp}")

        try:
            write_status(report)
        except OSError as exc:
            self._log(f"aviso: no se pudo guardar el estado: {exc}")

    @Slot()
    def _on_thread_finished(self) -> None:
        self._thread = None
        self._worker = None
        self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        if busy:
            self.busy_bar.setVisible(True)
            self.busy_bar.start()
            self.refresh_btn.setText("Buscando…")
            self.status_pill.set_status("Buscando actualizaciones…", "accent")
        else:
            self.busy_bar.stop()
            self.busy_bar.setVisible(False)
            self.refresh_btn.setText("Buscar actualizaciones")
        self._update_buttons()
        self._update_empty_states()

    def _update_counts(self) -> None:
        report = self.report
        total = report.total
        repos = report.repo_count
        aur = report.aur_count
        held = report.held_count
        self.counts_label.setText(
            f"{total} actualización{'es' if total != 1 else ''} · "
            f"{repos} repo{'s' if repos != 1 else ''} · {aur} AUR · "
            f"{held} en espera"
        )
        self.tabs.setTabText(0, f"Todo ({total})")
        self.tabs.setTabText(1, f"Pacman ({repos})")
        self.tabs.setTabText(2, f"AUR ({aur})")

        if self._busy:
            self.status_pill.set_status("Buscando actualizaciones…", "accent")
        elif report.errors:
            self.status_pill.set_status("Revisa los avisos", "warning")
        elif total == 0:
            self.status_pill.set_status("Todo al día", "success")
        else:
            plural = "actualización" if total == 1 else "actualizaciones"
            self.status_pill.set_status(f"{total} {plural}", "accent")
        self.status_pill.setToolTip(
            f"{total} actualización{'es' if total != 1 else ''} · "
            f"{repos} repo{'s' if repos != 1 else ''} · {aur} AUR · "
            f"{held} en espera"
        )
        self._update_empty_states()

    @Slot(int)
    def _on_tab_changed(self, index: int) -> None:
        if (
            self._auto_refresh
            and 0 <= index < len(TAB_KEYS)
            and TAB_KEYS[index] == "downgrade"
        ):
            self.downgrade_panel.ensure_loaded()

    def _update_empty_states(self) -> None:
        search = self.search.text().strip()
        for key, view in self.views.items():
            model = view.model()
            rows = model.rowCount() if model is not None else 0
            if self._busy and rows == 0:
                view.set_empty_state(
                    "Buscando actualizaciones…",
                    "Consultando repos oficiales y AUR",
                    icon="busy",
                )
            elif search and rows == 0:
                view.set_empty_state(
                    "Sin resultados",
                    f"No hay paquetes que coincidan con «{search}»",
                    icon="search",
                )
            elif self.report.total == 0 and self.report.errors:
                view.set_empty_state(
                    "No se pudo comprobar",
                    "Revisa la pestaña Logs para más detalles",
                    icon="search",
                )
            elif self.report.total == 0:
                view.set_empty_state(
                    "Todo está al día",
                    "No hay actualizaciones pendientes",
                    icon="check",
                )
            elif rows == 0:
                titles = {
                    "repo": "Sin actualizaciones de repos",
                    "aur": "Sin actualizaciones de AUR",
                }
                view.set_empty_state(
                    titles.get(key, "Sin actualizaciones"),
                    "Este apartado está al día",
                    icon="check",
                )
            else:
                view.set_empty_state("", "")

    def _update_buttons(self) -> None:
        has_selection = bool(self._selected_items())
        has_items = self.model.rowCount() > 0
        helper = (self.report.tools.get("aur_helper") if self.report else None) or detect_aur_helper()
        can_interact = not self._upgrade_running and (not self._busy or has_items)
        can_update = can_interact

        self.refresh_btn.setEnabled(not self._busy)
        self.update_repo_btn.setEnabled(can_update)
        self.hold_btn.setEnabled(can_interact and has_selection)
        self.release_btn.setEnabled(can_interact and has_selection)
        self.update_aur_btn.setEnabled(can_update and bool(helper))
        for panel in getattr(self, "panels", {}).values():
            panel.set_external_enabled(can_interact)
        if hasattr(self, "downgrade_panel"):
            self.downgrade_panel.set_external_enabled(not self._upgrade_running)

        if helper:
            self.update_aur_btn.setToolTip(f"Actualiza solo paquetes de AUR con {helper}")
        else:
            self.update_aur_btn.setToolTip("Instala yay o paru para actualizar paquetes de AUR")

        self.refresh_action.setEnabled(not self._busy)
        self.upgrade_repo_action.setEnabled(can_update)
        self.upgrade_aur_action.setEnabled(can_update and bool(helper))
        self.hold_action.setEnabled(can_interact and has_selection)
        self.unhold_action.setEnabled(can_interact and has_selection)

    def _apply_search(self, text: str) -> None:
        for proxy in self.proxies.values():
            proxy.set_search(text)
        if hasattr(self, "downgrade_panel"):
            self.downgrade_panel.set_search(text)
        self._sync_update_panels()
        self._update_empty_states()

    def _sync_update_panels(self) -> None:
        for panel in getattr(self, "panels", {}).values():
            model = panel.view.model()
            selection = panel.view.selectionModel()
            if (
                model is not None
                and selection is not None
                and model.rowCount() > 0
                and not selection.selectedRows()
            ):
                panel.view.selectRow(0)
            panel.update_details()

    def _toggle_links(self, checked: bool) -> None:
        self._apply_links_visibility(checked)
        self.settings.setValue("show-links", checked)

    def _apply_links_visibility(self, visible: bool) -> None:
        self._show_links = visible
        for view in self.views.values():
            view.setColumnHidden(1, not visible)

    def _focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    # ------------------------------------------------------------------
    # Selección y holds
    # ------------------------------------------------------------------
    def _current_table_view(self) -> QTableView | None:
        widget = self.tabs.currentWidget()
        if isinstance(widget, UpdateTabPanel):
            return widget.view
        if isinstance(widget, QTableView):
            return widget
        return None

    def _selected_items(self):
        view = self._current_table_view()
        if view is None:
            return []
        model = view.model()
        selection = view.selectionModel()
        if model is None or selection is None:
            return []
        items = []
        for index in selection.selectedRows():
            source_index = model.mapToSource(index)
            item = source_index.data(Qt.UserRole)
            if item is not None:
                items.append(item)
        return items

    def _set_held(self, held: bool) -> None:
        self._set_held_for(self._selected_items(), held)

    def _set_held_for(self, items, held: bool) -> None:
        if not items:
            return
        names = {item.name for item in items}
        holds = self.holds.load()
        if held:
            holds |= names
        else:
            holds -= names
        try:
            self.holds.save(holds)
        except OSError as exc:
            QMessageBox.critical(self, "Error", f"No se pudo guardar la lista de espera:\n{exc}")
            return

        # Se actualiza en el sitio: la ventana sigue abierta y no hace falta
        # volver a consultar repos/AUR para cambiar el estado de un paquete.
        self.model.set_held(names, held)
        action = "en espera" if held else "liberados"
        self._log(f"{len(names)} paquete(s) {action}: {', '.join(sorted(names))}")
        self.status_label.setText(f"{len(names)} paquete(s) {action}")
        self._select_names(names)
        self._sync_update_panels()
        self._update_counts()
        self._update_buttons()

    def _select_names(self, names: set[str]) -> None:
        """Mantiene seleccionados los paquetes recién marcados o liberados."""
        view = self._current_table_view()
        if view is None or view.model() is None:
            return
        model = view.model()
        selection = view.selectionModel()
        if selection is None:
            return
        selection.clearSelection()
        for row in range(model.rowCount()):
            index = model.index(row, 0)
            item = model.mapToSource(index).data(Qt.UserRole)
            if item is not None and item.name in names:
                selection.select(
                    index,
                    QItemSelectionModel.Select | QItemSelectionModel.Rows,
                )

    # ------------------------------------------------------------------
    # Actualización
    # ------------------------------------------------------------------
    def _confirm(self, title: str, command: list[str], needs_sudo: bool, holds: set[str]) -> bool:
        text = "Se ejecutará:\n\n  " + preview(command, needs_sudo)
        if holds:
            text += "\n\nEn espera (no se actualizarán):\n  " + ", ".join(sorted(holds))
        text += "\n\n¿Continuar?"
        answer = QMessageBox.question(
            self,
            title,
            text,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        return answer == QMessageBox.Yes

    def _run_command(
        self,
        command: list[str],
        needs_sudo: bool,
        on_done: Callable[[int], None] | None = None,
        status_text: str = "Actualización en curso… (escribe la contraseña en el terminal)",
    ) -> None:
        """Ejecuta la orden dentro del terminal embebido y vigila su final."""
        self._upgrade_running = True
        self._update_buttons()

        if not self.terminal.is_available():
            try:
                marker, _script = launch_in_terminal(command, needs_sudo=needs_sudo)
            except RuntimeError as exc:
                self._upgrade_running = False
                self._update_buttons()
                QMessageBox.critical(self, "Error", str(exc))
                return
            self._log("Terminal embebido no disponible; lanzado aparte: " + preview(command, needs_sudo))
            self._watch_marker(marker, on_done, status_text)
            return

        self.terminal_drawer.show_tab(1)
        marker = prepare_marker()
        line = shlex.join((["sudo"] if needs_sudo else []) + command)
        line += f"; echo $? > {shlex.quote(str(marker))}"
        self.terminal.send_command(line)
        self._log("Ejecutando en el terminal: " + preview(command, needs_sudo))
        self._watch_marker(marker, on_done, status_text)

    def _upgrade_repos(self) -> None:
        holds = self.holds.load()
        command = build_repo_command(holds)
        if not self._confirm("Actualizar repositorios", command, True, holds):
            return
        self._run_command(command, needs_sudo=True)

    def _install_contrib(self) -> None:
        command = ["pacman", "-S", "--needed", "pacman-contrib"]
        if not self._confirm("Instalar pacman-contrib", command, True, set()):
            return
        self._run_command(command, needs_sudo=True)

    def _upgrade_aur(self) -> None:
        holds = self.holds.load()
        helper = (self.report.tools.get("aur_helper") if self.report else None) or detect_aur_helper()
        command = build_aur_command(holds, helper)
        if not command:
            QMessageBox.warning(
                self,
                "AUR",
                "No hay ningún helper de AUR instalado.\n\n"
                "Instala yay o paru, por ejemplo:\n  sudo pacman -S yay",
            )
            return
        if not self._confirm("Actualizar AUR", command, False, holds):
            return
        self._run_command(command, needs_sudo=False)

    def _open_downgrade(self, initial_name: str = "") -> None:
        if self._upgrade_running:
            return
        self.tabs.setCurrentIndex(TAB_KEYS.index("downgrade"))
        self.downgrade_panel.ensure_loaded()
        if initial_name:
            self.search.setText(initial_name)
            self.downgrade_panel.select_package(initial_name)
        self.downgrade_panel.focus_packages()

    @Slot(object)
    def _on_downgrade_scan(self, report) -> None:
        self._log(
            f"Caché: {report.total} paquete(s) con {report.version_count} "
            "versión(es) anterior(es) disponibles."
        )
        for warning in report.errors:
            self._log("aviso: " + warning)

    def _downgrade(
        self,
        candidate: DowngradeCandidate,
        package: CachedPackage,
    ) -> None:
        if not package.path.exists():
            QMessageBox.warning(
                self,
                "Downgrade",
                f"El paquete ya no está en la caché:\n{package.path}",
            )
            return

        command = build_downgrade_command(package)
        text = (
            f"Se revertirá «{candidate.name}» de la versión instalada "
            f"{candidate.installed} a {package.version}.\n\n"
            f"Paquete en caché:\n  {package.path}\n\n"
            f"Se ejecutará:\n\n  {preview(command, needs_sudo=True)}\n\n"
            "¿Continuar?"
        )
        answer = QMessageBox.question(
            self,
            "Downgrade",
            text,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        self._pending_downgrade = (
            candidate.name,
            candidate.installed,
            package.version,
        )
        self._run_command(
            command,
            needs_sudo=True,
            on_done=self._on_downgrade_finished,
            status_text="Downgrade en curso… (escribe la contraseña en el terminal)",
        )

    def _on_downgrade_finished(self, exit_code: int) -> None:
        pending, self._pending_downgrade = self._pending_downgrade, None
        if pending is None:
            return
        name, previous, target = pending

        if exit_code != 0:
            self._log(f"El downgrade de {name} terminó con código {exit_code}.")
            QMessageBox.warning(
                self,
                "Downgrade",
                f"El proceso terminó con código {exit_code}.\n"
                "Revisa el terminal de la ventana para ver los detalles.",
            )
            return

        self._log(f"Downgrade completado: {name} {previous} → {target}.")
        self.status_label.setText(f"Downgrade completado: {name} {target}.")

        if name in self.holds.load():
            self._log(f"{name} ya estaba en la lista de excluidos.")
        else:
            answer = QMessageBox.question(
                self,
                "Añadir a excluidos",
                f"«{name}» se ha revertido a {target}.\n\n"
                "¿Añadirlo a la lista de excluidos de la app?\n\n"
                "Las próximas actualizaciones lo recibirán en el flag "
                f"--ignore={name} y no volverá a actualizarse por accidente.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if answer == QMessageBox.Yes:
                try:
                    self.holds.add(name)
                except OSError as exc:
                    QMessageBox.critical(
                        self,
                        "Error",
                        "No se pudo guardar la lista de excluidos:\n"
                        f"{exc}",
                    )
                else:
                    self._log(
                        f"{name} añadido a la lista de excluidos (--ignore)."
                    )

        self.refresh()

    def _watch_marker(
        self,
        marker: Path,
        on_done: Callable[[int], None] | None = None,
        status_text: str = "Actualización en curso… (escribe la contraseña en el terminal)",
    ) -> None:
        self._marker = marker
        self._marker_callback = on_done
        if self._marker_timer is None:
            self._marker_timer = QTimer(self)
            self._marker_timer.setInterval(1000)
            self._marker_timer.timeout.connect(self._check_marker)
        self._marker_timer.start()
        self.status_label.setText(status_text)

    @Slot()
    def _check_marker(self) -> None:
        if self._marker is None or not self._marker.exists():
            return
        assert self._marker_timer is not None
        self._marker_timer.stop()
        try:
            exit_code = int(self._marker.read_text(encoding="utf-8").strip() or "0")
        except (OSError, ValueError):
            exit_code = -1
        self._marker.unlink(missing_ok=True)
        self._marker = None
        self._upgrade_running = False
        callback, self._marker_callback = self._marker_callback, None
        self._update_buttons()

        if callback is not None:
            callback(exit_code)
            return

        if exit_code == 0:
            self._log("Actualización completada correctamente. Refrescando…")
            self.status_label.setText("Actualización completada. Refrescando…")
            self.refresh()
        else:
            self._log(f"La actualización terminó con código {exit_code}.")
            QMessageBox.warning(
                self,
                "Actualización",
                f"El proceso terminó con código {exit_code}.\n"
                "Revisa el terminal de la ventana para ver los detalles.",
            )

    def _start_shell(self) -> None:
        if not self.terminal.is_available():
            self.terminal_drawer.setCurrentIndex(0)
            self._sync_terminal_actions()
            self.status_label.setText(
                "Falta python-pyte: instala 'sudo pacman -S python-pyte' para el terminal embebido."
            )
            return
        self.terminal_drawer.setCurrentIndex(1)
        self._sync_terminal_actions()
        self.terminal.start()
        self.status_label.setText(
            "Terminal lista. Pulsa la pestaña «Terminal» para mostrarla."
        )

    def _restart_terminal(self) -> None:
        self.terminal_drawer.show_tab(1)
        if not self.terminal.is_available():
            self.status_label.setText(
                "Falta python-pyte: instala 'sudo pacman -S python-pyte' para el terminal embebido."
            )
            return
        self.terminal.restart()
        self.terminal.setFocus()
        self._upgrade_running = False
        self._marker_callback = None
        self._pending_downgrade = None
        self._update_buttons()
        self.status_label.setText("Terminal reiniciado.")

    @Slot(int)
    def _on_shell_exited(self, status: int) -> None:
        self.status_label.setText(
            "El terminal se ha cerrado. Pulsa Ctrl+Shift+T para abrir otro."
        )
        if self._marker_timer is not None:
            self._marker_timer.stop()
        self._marker_callback = None
        self._pending_downgrade = None
        self._upgrade_running = False
        self._update_buttons()

    # ------------------------------------------------------------------
    # Utilidades de interfaz
    # ------------------------------------------------------------------
    def _open_page(self, index) -> None:
        item = index.data(Qt.UserRole)
        if item is not None and item.url:
            QDesktopServices.openUrl(QUrl(item.url))

    def _context_menu(self, view: QTableView, position) -> None:
        index = view.indexAt(position)
        if not index.isValid():
            return
        view.setCurrentIndex(index)
        item = index.data(Qt.UserRole)
        if item is None:
            return

        menu = QMenu(self)
        open_action = menu.addAction("Abrir página del paquete")
        open_action.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(item.url)))
        menu.addSeparator()

        if item.held:
            hold_action = menu.addAction("Liberar (permitir actualización)")
            hold_action.triggered.connect(lambda: self._set_held_for([item], False))
        else:
            hold_action = menu.addAction("Mantener (no actualizar)")
            hold_action.triggered.connect(lambda: self._set_held_for([item], True))

        menu.addSeparator()
        downgrade_action = menu.addAction("Versiones anteriores en caché…")
        downgrade_action.triggered.connect(
            lambda: self._open_downgrade(item.name)
        )

        menu.addSeparator()
        copy_name = menu.addAction("Copiar nombre")
        copy_name.triggered.connect(lambda: QApplication.clipboard().setText(item.name))
        copy_version = menu.addAction("Copiar versión nueva")
        copy_version.triggered.connect(lambda: QApplication.clipboard().setText(item.new))

        menu.exec(view.viewport().mapToGlobal(position))

    def _log(self, message: str) -> None:
        # Los mensajes propios de la app van a la pestaña Logs; la salida real
        # de los comandos vive en la pestaña Terminal para no interferir con
        # el prompt del shell.
        timestamp = time.strftime("%H:%M:%S")
        self.log_text.appendPlainText(f"[{timestamp}] {message}")
        scrollbar = self.log_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _show_logs(self) -> None:
        self.terminal_drawer.show_tab(0)
        self.log_text.setFocus()
        self._sync_terminal_actions()

    def _show_terminal(self) -> None:
        self.terminal_drawer.show_tab(1)
        self.terminal.setFocus()
        self._sync_terminal_actions()

    @Slot(int)
    def _on_drawer_tab_changed(self, index: int) -> None:
        self._sync_terminal_actions()
        if self.terminal_drawer.is_expanded():
            if index == 1:
                self.terminal.setFocus()
            else:
                self.log_text.setFocus()

    @Slot(bool)
    def _on_drawer_expanded(self, expanded: bool) -> None:
        self._sync_terminal_actions()
        if expanded:
            current = self.terminal_drawer.currentWidget()
            if current is not None:
                current.setFocus()
            return
        # Se comprueba en el siguiente ciclo para que, al cerrar desde el menú,
        # el foco no se quede atrapado en un terminal ya oculto.
        QTimer.singleShot(0, self._restore_focus_after_collapse)

    def _restore_focus_after_collapse(self) -> None:
        if self.terminal_drawer.is_expanded():
            return
        focus = QApplication.focusWidget()
        if focus is not None and self.terminal_drawer.isAncestorOf(focus):
            self.search.setFocus()

    def _sync_terminal_actions(self) -> None:
        expanded = self.terminal_drawer.is_expanded()
        current = self.terminal_drawer.currentIndex()
        self.logs_action.setChecked(expanded and current == 0)
        self.terminal_action.setChecked(expanded and current == 1)

    def _about(self) -> None:
        QMessageBox.about(
            self,
            "Acerca de Actualizador de Arch",
            f"<h3>Actualizador de Arch</h3>"
            f"<p>Versión {__version__}</p>"
            "<p>Interfaz sobre <code>pacman</code>, <code>checkupdates</code> y el AUR.</p>"
            "<p>Cuatro pestañas: <b>Todo</b>, <b>Pacman</b>, <b>AUR</b> y "
            "<b>Revertir</b>. En las tres primeras la versión actual se muestra "
            "en rojo y la nueva en verde.</p>"
            "<p><b>Revertir</b> lista todos los paquetes instalados, con la "
            "versión instalada en verde y las versiones anteriores en amarillo. "
            "El panel derecho muestra el detalle y las versiones disponibles en "
            "las cachés de pacman, yay y paru "
            "(<code>/var/cache/pacman/pkg</code>, "
            "<code>~/.cache/yay/*</code> y "
            "<code>~/.cache/paru/clone/*</code>). Los paquetes con caché "
            "aparecen primero y el buscador filtra la lista.</p>"
            "<p>Al revertir un paquete puedes añadirlo a la lista de excluidos "
            "para que no vuelva a actualizarse por accidente.</p>"
            "<p>El panel inferior es un terminal real (zsh) embebido: pulsa "
            "la pestaña «Terminal» para desplegarlo hasta la barra de búsqueda "
            "y vuelve a pulsarla para ocultarlo. Ahí se ejecutan las "
            "actualizaciones y se escribe la contraseña de <code>sudo</code>.</p>"
            "<p>Los repos oficiales se actualizan siempre con una actualización "
            "completa (<code>pacman -Syu</code>); los paquetes en espera se "
            "excluyen con <code>--ignore</code>.</p>",
        )

    def closeEvent(self, event) -> None:
        if self._upgrade_running:
            answer = QMessageBox.question(
                self,
                "Actualización en curso",
                "Hay una actualización ejecutándose en el terminal.\n\n"
                "Si cierras la ventana se interrumpirá el proceso y podrías "
                "dejar una transacción a medias. ¿Cerrar de todas formas?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return

        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("tab", self.tabs.currentIndex())
        if self._theme_watcher is not None:
            self._theme_watcher.stop()
        self.busy_bar.stop()
        if self._marker_timer is not None:
            self._marker_timer.stop()
        if self._thread is not None and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(3000)
        self.downgrade_panel.stop_scan()
        self.terminal.stop()
        super().closeEvent(event)
