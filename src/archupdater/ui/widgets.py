"""Widgets personalizados: pestañas animadas, tarjetas y estados vacíos."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .theme import Theme


def line_icon(name: str, color: str, size: int = 16) -> QIcon:
    """Dibuja iconos de línea propios para no depender del tema de iconos."""
    scale = 2
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(scale, scale)
    painter.setPen(
        QPen(
            QColor(color),
            1.6,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if name == "refresh":
        painter.drawArc(QRectF(3.0, 3.0, 10.0, 10.0), 35 * 16, 285 * 16)
        painter.drawPolyline(
            [QPointF(12.3, 2.4), QPointF(12.3, 5.3), QPointF(9.4, 5.3)]
        )
    elif name == "search":
        painter.drawEllipse(QRectF(3.0, 3.0, 7.4, 7.4))
        painter.drawLine(QPointF(9.5, 9.5), QPointF(13.0, 13.0))
    elif name in {"lock", "unlock"}:
        painter.drawRoundedRect(QRectF(4.0, 7.0, 8.0, 6.4), 1.8, 1.8)
        if name == "lock":
            painter.drawArc(QRectF(5.2, 2.9, 5.6, 7.2), 0, 180 * 16)
        else:
            painter.drawArc(QRectF(5.2, 2.9, 5.6, 7.2), 20 * 16, 160 * 16)
            painter.drawLine(QPointF(10.8, 4.2), QPointF(12.9, 2.7))
        painter.setBrush(QColor(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(8.0, 10.1), 0.9, 0.9)
    elif name == "update":
        painter.drawLine(QPointF(8.0, 2.4), QPointF(8.0, 10.0))
        painter.drawLine(QPointF(8.0, 10.0), QPointF(4.8, 6.8))
        painter.drawLine(QPointF(8.0, 10.0), QPointF(11.2, 6.8))
        painter.drawLine(QPointF(3.4, 13.0), QPointF(12.6, 13.0))
    elif name == "downgrade":
        painter.drawArc(QRectF(3.0, 3.0, 10.0, 10.0), -140 * 16, 285 * 16)
        painter.drawPolyline(
            [QPointF(3.7, 2.4), QPointF(3.7, 5.3), QPointF(6.6, 5.3)]
        )
    elif name in {"chevron-up", "chevron-down"}:
        if name == "chevron-up":
            painter.drawLine(QPointF(4.2, 10.0), QPointF(8.0, 6.2))
            painter.drawLine(QPointF(8.0, 6.2), QPointF(11.8, 10.0))
        else:
            painter.drawLine(QPointF(4.2, 6.2), QPointF(8.0, 10.0))
            painter.drawLine(QPointF(8.0, 10.0), QPointF(11.8, 6.2))
    elif name == "terminal":
        painter.drawRoundedRect(QRectF(2.4, 3.2, 11.2, 9.6), 2.0, 2.0)
        painter.drawLine(QPointF(5.0, 6.4), QPointF(6.8, 8.0))
        painter.drawLine(QPointF(6.8, 8.0), QPointF(5.0, 9.6))
        painter.drawLine(QPointF(8.2, 9.6), QPointF(11.0, 9.6))
    elif name == "menu":
        for y in (4.0, 8.0, 12.0):
            painter.drawLine(QPointF(3.2, y), QPointF(12.8, y))

    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return QIcon(pixmap)


class AnimatedTabBar(QWidget):
    """Barra de pestañas dibujada a mano con un indicador deslizante."""

    activated = Signal(int)
    clicked = Signal(int)

    def __init__(self, theme: Theme, parent=None, compact: bool = False):
        super().__init__(parent)
        self._theme = theme
        self._compact = compact
        self._labels: list[str] = []
        self._current = -1
        self._hover = -1
        self._hover_t = 0.0
        self._indicator = QRectF()
        self._gap = 4.0
        self._pad_x = 14.0 if compact else 16.0
        self._bar_height = 36 if compact else 42

        self.setFixedHeight(self._bar_height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

        font = self.font()
        if font.pointSizeF() > 0:
            font.setPointSizeF(max(8.5, font.pointSizeF() - (0.5 if compact else 0.0)))
        else:  # pragma: no cover - fuentes en píxeles
            font.setPixelSize(12 if compact else 13)
        self.setFont(font)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(240)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_indicator_value)

        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)

    # --- API ---------------------------------------------------------
    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.update()

    def add_tab(self, label: str) -> None:
        self._labels.append(label)
        self.updateGeometry()
        if self._current < 0:
            self.set_current_index(0, animate=False)
        self.update()

    def set_tab_text(self, index: int, text: str) -> None:
        if not (0 <= index < len(self._labels)):
            return
        self._labels[index] = text
        self.updateGeometry()
        # Un cambio de texto puede mover las pestañas posteriores; se recalcula
        # el indicador para que no quede desalineado.
        self._anim.stop()
        self._indicator = self._tab_rect(self._current)
        self.update()

    def tab_text(self, index: int) -> str:
        if 0 <= index < len(self._labels):
            return self._labels[index]
        return ""

    def count(self) -> int:
        return len(self._labels)

    def current_index(self) -> int:
        return self._current

    def set_current_index(self, index: int, animate: bool = True) -> None:
        if not (0 <= index < len(self._labels)):
            return
        if index == self._current and not self._indicator.isNull():
            return
        self._current = index
        self._move_indicator(animate)
        self.update()

    # --- Geometría ---------------------------------------------------
    def _font_for(self, active: bool) -> QFont:
        font = QFont(self.font())
        font.setWeight(QFont.Weight.DemiBold if active else QFont.Weight.Medium)
        return font

    def _tab_width(self, index: int) -> float:
        # Se mide con la fuente activa para que el ancho no cambie al seleccionar.
        metrics = QFontMetrics(self._font_for(True))
        return max(64.0, metrics.horizontalAdvance(self._labels[index]) + self._pad_x * 2)

    def _tab_rect(self, index: int) -> QRectF:
        if not (0 <= index < len(self._labels)):
            return QRectF()
        x = 4.0
        for previous in range(index):
            x += self._tab_width(previous) + self._gap
        width = self._tab_width(index)
        return QRectF(x, 4.0, width, self.height() - 8.0)

    def _tab_at(self, position: QPointF) -> int:
        for index in range(len(self._labels)):
            if self._tab_rect(index).contains(position):
                return index
        return -1

    def _move_indicator(self, animate: bool) -> None:
        target = self._tab_rect(self._current)
        if not animate or self._indicator.isNull():
            self._anim.stop()
            self._indicator = target
            self.update()
            return
        self._anim.stop()
        self._anim.setStartValue(self._indicator)
        self._anim.setEndValue(target)
        self._anim.start()

    # --- Animaciones -------------------------------------------------
    def _on_indicator_value(self, value) -> None:
        self._indicator = value
        self.update()

    def _set_hover(self, index: int) -> None:
        if index == self._hover:
            return
        self._hover = index
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_t)
        self._hover_anim.setEndValue(1.0 if index >= 0 else 0.0)
        self._hover_anim.start()

    def _on_hover_value(self, value) -> None:
        self._hover_t = float(value)
        self.update()

    # --- Eventos -----------------------------------------------------
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        if 0 <= self._hover < len(self._labels) and self._hover != self._current:
            if self._hover_t > 0.0:
                hover = self._theme.color(self._theme.text, 0.06 * self._hover_t)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(hover)
                painter.drawRoundedRect(self._tab_rect(self._hover), 9, 9)

        if self._current >= 0 and not self._indicator.isNull():
            painter.setPen(QPen(self._theme.color(self._theme.accent, 0.36), 1.0))
            painter.setBrush(self._theme.color(self._theme.accent, 0.15))
            painter.drawRoundedRect(self._indicator, 9, 9)

        for index, label in enumerate(self._labels):
            rect = self._tab_rect(index)
            painter.setFont(self._font_for(index == self._current))
            if index == self._current:
                color = QColor(self._theme.accent_text)
            elif index == self._hover:
                color = QColor(self._theme.text)
            else:
                color = QColor(self._theme.muted)
            painter.setPen(color)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

        painter.end()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._anim.stop()
        target = self._tab_rect(self._current)
        if not target.isNull():
            self._indicator = target
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            index = self._tab_at(event.position())
            if index >= 0:
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self.clicked.emit(index)
                if index != self._current:
                    self.set_current_index(index, animate=True)
                    self.activated.emit(index)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        self._set_hover(self._tab_at(event.position()))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._set_hover(-1)
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
        ):
            if not self._labels:
                return
            if event.key() == Qt.Key.Key_Home:
                index = 0
            elif event.key() == Qt.Key.Key_End:
                index = len(self._labels) - 1
            elif event.key() == Qt.Key.Key_Left:
                index = max(0, self._current - 1)
            else:
                index = min(len(self._labels) - 1, self._current + 1)
            if index != self._current:
                self.set_current_index(index, animate=True)
                self.activated.emit(index)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit(self._current)
            return
        super().keyPressEvent(event)


class AnimatedTabWidget(QFrame):
    """Contenedor tipo QTabWidget con barra animada y transición de página."""

    currentChanged = Signal(int)

    def __init__(
        self,
        theme: Theme,
        animate_pages: bool = True,
        compact: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("tabCard")
        self._theme = theme
        self._animate_pages = animate_pages
        self._page_anim: QPropertyAnimation | None = None
        self._page_effect_widget: QWidget | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(2)

        self._bar = AnimatedTabBar(theme, self, compact=compact)
        self._stack = QStackedWidget(self)
        layout.addWidget(self._bar)
        layout.addWidget(self._stack, 1)

        self._bar.activated.connect(self.setCurrentIndex)

    # --- API compatible con QTabWidget -------------------------------
    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._bar.set_theme(theme)
        self.update()

    def addTab(self, widget: QWidget, label: str) -> int:
        index = self._stack.addWidget(widget)
        self._bar.add_tab(label)
        if self._stack.count() == 1:
            self._stack.setCurrentIndex(0)
            self._bar.set_current_index(0, animate=False)
            self.currentChanged.emit(0)
        return index

    def count(self) -> int:
        return self._stack.count()

    def currentIndex(self) -> int:
        return self._stack.currentIndex()

    def setCurrentIndex(self, index: int) -> None:
        if not (0 <= index < self._stack.count()):
            return
        if index == self._stack.currentIndex() and index == self._bar.current_index():
            return
        self._bar.set_current_index(index, animate=True)
        self._stack.setCurrentIndex(index)
        self._animate_page(self._stack.currentWidget())
        self.currentChanged.emit(index)

    def currentWidget(self) -> QWidget | None:
        return self._stack.currentWidget()

    def widget(self, index: int) -> QWidget | None:
        return self._stack.widget(index)

    def setTabText(self, index: int, text: str) -> None:
        self._bar.set_tab_text(index, text)

    def tabText(self, index: int) -> str:
        return self._bar.tab_text(index)

    def tabBar(self) -> AnimatedTabBar:
        return self._bar

    # --- Animación de página -----------------------------------------
    def _animate_page(self, widget: QWidget | None) -> None:
        if not self._animate_pages or widget is None or not self.isVisible():
            return

        if self._page_anim is not None:
            self._page_anim.stop()
            self._page_anim = None
        if self._page_effect_widget is not None:
            self._page_effect_widget.setGraphicsEffect(None)
            self._page_effect_widget = None

        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.0)
        widget.setGraphicsEffect(effect)
        self._page_effect_widget = widget

        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(180)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: self._finish_page_anim(widget))
        self._page_anim = anim
        anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)

    def _finish_page_anim(self, widget: QWidget) -> None:
        if self._page_effect_widget is widget:
            widget.setGraphicsEffect(None)
            self._page_effect_widget = None
        self._page_anim = None


class TerminalDrawer(QFrame):
    """Panel inferior de Logs/Terminal con apertura animada.

    Cerrado solo muestra su barra de acciones; al abrirse crece hasta cubrir
    todo el área de contenido, justo debajo de la barra de búsqueda.
    """

    currentChanged = Signal(int)
    expandedChanged = Signal(bool)

    BAR_HEIGHT = 46
    CONTENT_MARGIN = 8
    ANIMATION_MS = 300

    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self._theme = theme
        self._expanded = False
        self._bar_height = self.BAR_HEIGHT
        self._content_margin = self.CONTENT_MARGIN

        self.setObjectName("terminalDrawer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumHeight(self._bar_height)

        self._bar = QWidget(self)
        self._bar.setObjectName("terminalDrawerBar")
        bar_layout = QHBoxLayout(self._bar)
        bar_layout.setContentsMargins(8, 0, 8, 0)
        bar_layout.setSpacing(8)

        self._tabs = AnimatedTabBar(theme, self._bar, compact=True)
        self._tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._tabs.setToolTip(
            "Pulsa una pestaña para desplegar el panel; púlsala otra vez para ocultarlo"
        )
        self._tabs.clicked.connect(self._on_tab_clicked)
        self._tabs.activated.connect(self._on_tab_activated)
        bar_layout.addWidget(self._tabs, 1, Qt.AlignmentFlag.AlignVCenter)

        self._content = QStackedWidget(self)
        self._content.setObjectName("terminalDrawerContent")
        self._content.setVisible(False)

        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(self.ANIMATION_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._on_animation_finished)

        if parent is not None:
            parent.installEventFilter(self)

        self.sync_geometry()

    # --- API ---------------------------------------------------------
    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._tabs.set_theme(theme)
        self.update()

    def addTab(self, widget: QWidget, label: str) -> int:
        index = self._content.addWidget(widget)
        self._tabs.add_tab(label)
        if self._content.count() == 1:
            self._content.setCurrentIndex(0)
            self._tabs.set_current_index(0, animate=False)
            self.currentChanged.emit(0)
        return index

    def count(self) -> int:
        return self._content.count()

    def currentIndex(self) -> int:
        return self._content.currentIndex()

    def setCurrentIndex(self, index: int) -> None:
        if not (0 <= index < self._content.count()):
            return
        if index == self._content.currentIndex() and index == self._tabs.current_index():
            return
        self._content.setCurrentIndex(index)
        self._tabs.set_current_index(index, animate=True)
        self.currentChanged.emit(index)

    def currentWidget(self) -> QWidget | None:
        return self._content.currentWidget()

    def widget(self, index: int) -> QWidget | None:
        return self._content.widget(index)

    def setTabText(self, index: int, text: str) -> None:
        self._tabs.set_tab_text(index, text)

    def tabText(self, index: int) -> str:
        return self._tabs.tab_text(index)

    def tabBar(self) -> AnimatedTabBar:
        return self._tabs

    def show_tab(self, index: int) -> None:
        self.setCurrentIndex(index)
        self.expand()

    def is_expanded(self) -> bool:
        return self._expanded

    def toggle(self) -> None:
        if self._expanded:
            self.collapse()
        else:
            # Sin botón en la barra, el atajo abre directamente el terminal.
            if self._content.count() > 1:
                self.setCurrentIndex(1)
            self.expand()

    # --- Animación ---------------------------------------------------
    def expand(self, animate: bool = True) -> None:
        if self._expanded:
            return
        self._expanded = True
        self._content.setVisible(True)
        self.raise_()
        self._position_children()
        target = self._expanded_rect()
        if animate and self.isVisible():
            self._animate_to(target)
        else:
            self.setGeometry(target)
        self.expandedChanged.emit(True)

    def collapse(self, animate: bool = True) -> None:
        if not self._expanded:
            return
        self._expanded = False
        self._content.setVisible(True)
        self._position_children()
        target = self._collapsed_rect()
        if animate and self.isVisible():
            self._animate_to(target)
        else:
            self.setGeometry(target)
            self._content.setVisible(False)
        self.expandedChanged.emit(False)

    def sync_geometry(self) -> None:
        if self._anim.state() == QAbstractAnimation.State.Running:
            self._anim.stop()
        self._position_children()
        target = self._expanded_rect() if self._expanded else self._collapsed_rect()
        self.setGeometry(target)
        if not self._expanded:
            self._content.setVisible(False)

    def _animate_to(self, target: QRect) -> None:
        self._anim.stop()
        self._anim.setStartValue(self.geometry())
        self._anim.setEndValue(target)
        self._anim.start()

    def _on_animation_finished(self) -> None:
        self._content.setVisible(self._expanded)

    def _expanded_rect(self) -> QRect:
        parent = self.parentWidget()
        if parent is None:
            return QRect(0, 0, self.width(), self.height())
        return QRect(0, 0, parent.width(), parent.height())

    def _collapsed_rect(self) -> QRect:
        parent = self.parentWidget()
        if parent is None:
            return QRect(0, 0, self.width(), self._bar_height)
        height = min(self._bar_height, parent.height())
        return QRect(0, max(0, parent.height() - height), parent.width(), height)

    def _position_children(self) -> None:
        parent = self.parentWidget()
        width = parent.width() if parent is not None else self.width()
        expanded_height = parent.height() if parent is not None else self.height()
        self._bar.setGeometry(0, 0, max(0, width), self._bar_height)
        content_width = max(0, width - self._content_margin * 2)
        content_height = max(
            0, expanded_height - self._bar_height - self._content_margin
        )
        self._content.setGeometry(
            self._content_margin,
            self._bar_height,
            content_width,
            content_height,
        )

    def _on_tab_clicked(self, index: int) -> None:
        # Un clic despliega el panel; otro clic sobre la misma pestaña lo
        # repliega. Las pestañas son el único control del cajón.
        if self._expanded and index == self._content.currentIndex():
            self.collapse()
            return
        self.setCurrentIndex(index)
        self.expand()

    def _on_tab_activated(self, index: int) -> None:
        self.setCurrentIndex(index)
        self.expand()

    # --- Eventos -----------------------------------------------------
    def eventFilter(self, obj, event) -> bool:
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.sync_geometry()
        return super().eventFilter(obj, event)


class PulseBar(QWidget):
    """Línea de progreso indeterminada, fina y animada."""

    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self._theme = theme
        self._pos = 0.0
        self.setFixedHeight(3)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1150)
        self._anim.setLoopCount(-1)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._anim.valueChanged.connect(self._on_value)

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.update()

    def start(self) -> None:
        if self._anim.state() != QAbstractAnimation.State.Running:
            self._anim.start()

    def stop(self) -> None:
        self._anim.stop()
        self._pos = 0.0
        self.update()

    def _on_value(self, value) -> None:
        self._pos = float(value)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._theme.color(self._theme.border, 0.55))
        painter.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 1.5, 1.5)

        segment = max(48.0, self.width() * 0.28)
        x = (self.width() + segment) * self._pos - segment
        painter.setBrush(self._theme.color(self._theme.accent))
        painter.drawRoundedRect(QRectF(x, 0, segment, self.height()), 1.5, 1.5)
        painter.end()


class AppLogo(QWidget):
    """Icono de la app dibujado con un degradado y una flecha."""

    def __init__(self, theme: Theme, size: int = 42, parent=None):
        super().__init__(parent)
        self._theme = theme
        self.setFixedSize(size, size)

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)

        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0.0, QColor(self._theme.accent_hover))
        gradient.setColorAt(1.0, QColor(self._theme.accent_pressed))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRoundedRect(rect, 13, 13)

        pen = QPen(
            QColor(self._theme.on_accent),
            2.2,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        cx = rect.center().x()
        top = rect.top() + rect.height() * 0.27
        bottom = rect.top() + rect.height() * 0.68
        painter.drawLine(QPointF(cx, bottom), QPointF(cx, top))
        painter.drawLine(
            QPointF(cx, top),
            QPointF(cx - rect.width() * 0.16, top + rect.height() * 0.16),
        )
        painter.drawLine(
            QPointF(cx, top),
            QPointF(cx + rect.width() * 0.16, top + rect.height() * 0.16),
        )
        painter.drawLine(
            QPointF(cx - rect.width() * 0.22, bottom + rect.height() * 0.10),
            QPointF(cx + rect.width() * 0.22, bottom + rect.height() * 0.10),
        )
        painter.end()


class StatusPill(QFrame):
    """Pequeña etiqueta con un punto de color y un resumen del estado."""

    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self._theme = theme
        self._tone = "accent"
        self.setObjectName("statusPill")
        self.setFixedHeight(26)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 12, 0)
        layout.setSpacing(6)

        self.dot = QLabel("●", self)
        self.dot.setFixedWidth(10)
        self.dot.setStyleSheet(
            f"color: {theme.accent}; font-size: 12px; background: transparent;"
        )
        self.text = QLabel("Listo", self)
        self.text.setObjectName("statusPillText")
        layout.addWidget(self.dot)
        layout.addWidget(self.text)

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._apply_dot_color()

    def _apply_dot_color(self) -> None:
        colors = {
            "accent": self._theme.accent,
            "success": self._theme.success,
            "warning": self._theme.warning,
            "muted": self._theme.muted,
        }
        self.dot.setStyleSheet(
            f"color: {colors.get(self._tone, self._theme.accent)}; "
            "font-size: 12px; background: transparent;"
        )

    def set_status(self, text: str, tone: str = "accent") -> None:
        self._tone = tone
        self.text.setText(text)
        self._apply_dot_color()
        # QLabel cambia su sizeHint al actualizar el texto; se fuerza el
        # recálculo para que la píldora no recorte estados largos.
        self.text.updateGeometry()
        self.updateGeometry()
        self.adjustSize()


class TableColorDelegate(QStyledItemDelegate):
    """Respeta el color semántico de cada celda también al seleccionarla."""

    def initStyleOption(self, option: QStyleOptionViewItem, index) -> None:
        super().initStyleOption(option, index)
        value = index.data(Qt.ItemDataRole.ForegroundRole)
        if isinstance(value, QColor):
            brush = QBrush(value)
        elif isinstance(value, QBrush):
            brush = value
        else:
            return
        option.palette.setBrush(QPalette.ColorRole.Text, brush)
        option.palette.setBrush(QPalette.ColorRole.HighlightedText, brush)


@dataclass(frozen=True)
class ColumnSpec:
    """Política de ancho para una columna de ``UpdateTableView``."""

    min_width: int
    preferred_max: int = 0
    priority: int = 1  # 0 = columna principal (estira); mayor = se recorta primero


class ElidedLabel(QLabel):
    """QLabel que no infla el ancho mínimo del panel y elide con «…» si no cabe."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text if text and text != "—" else "")
        self.updateGeometry()
        self.update()

    def paintEvent(self, event) -> None:
        rect = self.contentsRect()
        full = self.text()
        if not full or rect.width() <= 0:
            super().paintEvent(event)
            return
        metrics = self.fontMetrics()
        if metrics.horizontalAdvance(full) <= rect.width():
            super().paintEvent(event)
            return

        painter = QPainter(self)
        elided = metrics.elidedText(
            full, Qt.TextElideMode.ElideRight, rect.width()
        )
        self.style().drawItemText(
            painter,
            rect,
            int(self.alignment()),
            self.palette(),
            self.isEnabled(),
            elided,
            self.foregroundRole(),
        )
        painter.end()


class VersionSummaryCard(QFrame):
    """Tarjeta de comparación de versiones que se apila si las versiones son largas."""

    def __init__(
        self,
        left_caption: str,
        right_caption: str,
        left_object_name: str,
        right_object_name: str,
        parent=None,
        min_parent_height_for_stack: int = 0,
    ):
        super().__init__(parent)
        self.setObjectName("downgradeVersionSummary")
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self._min_parent_height_for_stack = min_parent_height_for_stack

        self._layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._layout.setContentsMargins(12, 9, 12, 9)
        self._layout.setSpacing(10)

        self._left_widget = QWidget(self)
        left_box = QVBoxLayout(self._left_widget)
        left_box.setContentsMargins(0, 0, 0, 0)
        left_box.setSpacing(2)
        self._left_caption = QLabel(left_caption, self._left_widget)
        self._left_caption.setObjectName("versionCaption")
        self.left_label = ElidedLabel("—", self._left_widget)
        self.left_label.setObjectName(left_object_name)
        left_box.addWidget(self._left_caption)
        left_box.addWidget(self.left_label)
        self._layout.addWidget(self._left_widget, 1)

        self._arrow = QLabel("→", self)
        self._arrow.setObjectName("downgradeArrow")
        self._arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._layout.addWidget(self._arrow)

        self._right_widget = QWidget(self)
        right_box = QVBoxLayout(self._right_widget)
        right_box.setContentsMargins(0, 0, 0, 0)
        right_box.setSpacing(2)
        self._right_caption = QLabel(right_caption, self._right_widget)
        self._right_caption.setObjectName("versionCaption")
        self.right_label = ElidedLabel("—", self._right_widget)
        self.right_label.setObjectName(right_object_name)
        right_box.addWidget(self._right_caption)
        right_box.addWidget(self.right_label)
        self._layout.addWidget(self._right_widget, 1)

        if self._min_parent_height_for_stack > 0 and parent is not None:
            parent.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self._update_orientation()
        return super().eventFilter(obj, event)

    def set_versions(self, left: str, right: str) -> None:
        self.left_label.setText(left)
        self.right_label.setText(right)
        self._update_orientation()

    def is_stacked(self) -> bool:
        return self._layout.direction() == QBoxLayout.Direction.TopToBottom

    def _needed_horizontal_width(self) -> int:
        margins = self._layout.contentsMargins()
        left_w = max(
            self._left_caption.fontMetrics().horizontalAdvance(self._left_caption.text()),
            self.left_label.fontMetrics().horizontalAdvance(self.left_label.text()),
        )
        right_w = max(
            self._right_caption.fontMetrics().horizontalAdvance(self._right_caption.text()),
            self.right_label.fontMetrics().horizontalAdvance(self.right_label.text()),
        )
        arrow_w = max(18, self._arrow.fontMetrics().horizontalAdvance("→"))
        return margins.left() + margins.right() + left_w + right_w + arrow_w + 2 * 10 + 12

    def _update_orientation(self) -> None:
        width = self.width()
        parent = self.parentWidget()
        has_vertical_room = (
            self._min_parent_height_for_stack <= 0
            or parent is None
            or parent.height() <= 0
            or parent.height() >= self._min_parent_height_for_stack
        )
        stacked = (
            has_vertical_room
            and width > 0
            and self._needed_horizontal_width() > width
        )
        target_dir = (
            QBoxLayout.Direction.TopToBottom
            if stacked
            else QBoxLayout.Direction.LeftToRight
        )
        if self._layout.direction() != target_dir:
            self._layout.setDirection(target_dir)
            self._layout.setSpacing(6 if stacked else 10)
            self._arrow.setVisible(not stacked)
            self._layout.setStretchFactor(self._left_widget, 0 if stacked else 1)
            self._layout.setStretchFactor(self._right_widget, 0 if stacked else 1)
            self._layout.activate()
            self.updateGeometry()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_orientation()


class UpdateTableView(QTableView):
    """Tabla de paquetes con un estado vacío dibujado y centrado."""

    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self._theme = theme
        self._empty_title = "Sin datos todavía"
        self._empty_subtitle = "Pulsa «Buscar actualizaciones» para empezar"
        self._empty_icon = "search"
        self._column_specs: dict[int, ColumnSpec] = {}
        self._adjusting_columns = False
        self._user_resized_columns = False
        self._header_drag_candidate = False
        self._connected_model = None
        self._adjust_timer = QTimer(self)
        self._adjust_timer.setSingleShot(True)
        self._adjust_timer.setInterval(0)
        self._adjust_timer.timeout.connect(self.adjust_columns)

        self.setObjectName("updatesTable")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setSortingEnabled(True)
        self.setCornerButtonEnabled(False)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setItemDelegate(TableColorDelegate(self))
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(38)
        self.horizontalHeader().setFixedHeight(36)
        self.horizontalHeader().sectionResized.connect(self._on_section_resized)
        self.horizontalHeader().viewport().installEventFilter(self)
        self.viewport().setAutoFillBackground(False)

    def configure_columns(self, specs: dict[int, ColumnSpec]) -> None:
        """Configura columnas interactivas con ajuste inteligente de anchos."""
        self._column_specs = dict(specs)
        self._user_resized_columns = False
        header = self.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(48)
        self._adjusting_columns = True
        try:
            for col in specs:
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        finally:
            self._adjusting_columns = False
        self._schedule_column_adjust()

    def setModel(self, model) -> None:
        if self._connected_model is not None:
            for signal in (
                self._connected_model.modelReset,
                self._connected_model.rowsInserted,
                self._connected_model.rowsRemoved,
                self._connected_model.dataChanged,
                self._connected_model.layoutChanged,
            ):
                try:
                    signal.disconnect(self._schedule_column_adjust)
                except (RuntimeError, TypeError):
                    pass
            self._connected_model = None
        super().setModel(model)
        if model is not None:
            for signal in (
                model.modelReset,
                model.rowsInserted,
                model.rowsRemoved,
                model.dataChanged,
                model.layoutChanged,
            ):
                signal.connect(self._schedule_column_adjust)
            self._connected_model = model
        self._schedule_column_adjust()

    def setColumnHidden(self, column: int, hide: bool) -> None:
        self._adjusting_columns = True
        try:
            super().setColumnHidden(column, hide)
        finally:
            self._adjusting_columns = False
        if self._column_specs:
            self._user_resized_columns = False
            if self.viewport().width() > 0:
                self.adjust_columns()
            else:
                self._schedule_column_adjust()

    def _schedule_column_adjust(self, *_args) -> None:
        if self._column_specs and not self._user_resized_columns:
            self._adjust_timer.start()

    def _on_section_resized(
        self, _logical_index: int, _old_size: int, _new_size: int
    ) -> None:
        if not self._adjusting_columns and self._header_drag_candidate:
            self._user_resized_columns = True

    def eventFilter(self, obj, event) -> bool:
        header = self.horizontalHeader()
        if obj is header.viewport():
            if (
                event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
            ):
                self._header_drag_candidate = (
                    header.cursor().shape() == Qt.CursorShape.SplitHCursor
                )
            elif event.type() == QEvent.Type.MouseButtonRelease:
                self._header_drag_candidate = False
        return super().eventFilter(obj, event)

    def _compute_column_widths(self, available: int) -> dict[int, int]:
        header = self.horizontalHeader()
        model = self.model()
        if model is None or available <= 0 or not self._column_specs:
            return {}

        visible = [
            col
            for col in range(model.columnCount())
            if not self.isColumnHidden(col) and col in self._column_specs
        ]
        if not visible:
            return {}

        primary = next(
            (col for col in visible if self._column_specs[col].priority == 0),
            visible[0],
        )

        widths: dict[int, int] = {}
        for col in visible:
            spec = self._column_specs[col]
            header_hint = header.sectionSizeHint(col)
            content_hint = self.sizeHintForColumn(col)
            natural = max(spec.min_width, header_hint, content_hint)
            if col == primary:
                widths[col] = max(spec.min_width, min(natural, 280))
            else:
                widths[col] = natural

        total = sum(widths.values())
        if total <= available:
            widths[primary] += available - total
            return widths

        excess = total - available
        priorities = sorted(
            {
                self._column_specs[col].priority
                for col in visible
                if col != primary
            },
            reverse=True,
        )

        def _shrink_group(
            cols: list[int], floors: dict[int, int], remaining: int
        ) -> int:
            slack = {col: max(0, widths[col] - floors[col]) for col in cols}
            total_slack = sum(slack.values())
            if total_slack <= 0 or remaining <= 0:
                return remaining
            if total_slack <= remaining:
                for col, amount in slack.items():
                    widths[col] -= amount
                return remaining - total_slack

            cuts: dict[int, int] = {}
            remainders: list[tuple[float, int]] = []
            assigned = 0
            for col in cols:
                exact = remaining * slack[col] / total_slack
                cut = min(slack[col], int(exact))
                cuts[col] = cut
                assigned += cut
                remainders.append((exact - cut, col))
            leftover = remaining - assigned
            for _frac, col in sorted(remainders, reverse=True):
                if leftover <= 0:
                    break
                if cuts[col] < slack[col]:
                    cuts[col] += 1
                    leftover -= 1
            for col, cut in cuts.items():
                widths[col] -= cut
            return 0

        for priority in priorities:
            if excess <= 0:
                break
            group = [
                col
                for col in visible
                if col != primary
                and self._column_specs[col].priority == priority
            ]
            soft_floors = {
                col: (
                    max(
                        self._column_specs[col].min_width,
                        self._column_specs[col].preferred_max,
                    )
                    if self._column_specs[col].preferred_max > 0
                    else widths[col]
                )
                for col in group
            }
            excess = _shrink_group(group, soft_floors, excess)
            if excess <= 0:
                break
            hard_floors = {
                col: self._column_specs[col].min_width for col in group
            }
            excess = _shrink_group(group, hard_floors, excess)

        if excess > 0:
            primary_floor = self._column_specs[primary].min_width
            reclaim = min(excess, max(0, widths[primary] - primary_floor))
            widths[primary] -= reclaim

        return widths

    def adjust_columns(self) -> None:
        """Recalcula los anchos de columna para evitar que el nombre quede aplastado."""
        if self._adjusting_columns or not self._column_specs:
            return
        available = self.viewport().width()
        if available <= 0:
            return
        widths = self._compute_column_widths(available)
        if not widths:
            return
        header = self.horizontalHeader()
        self._adjusting_columns = True
        try:
            for col, width in widths.items():
                if header.sectionSize(col) != width:
                    header.resizeSection(col, width)
        finally:
            self._adjusting_columns = False

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._column_specs and not self._user_resized_columns:
            self.adjust_columns()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._column_specs and not self._user_resized_columns:
            self._schedule_column_adjust()

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.viewport().update()
        self.update()

    def set_empty_state(self, title: str, subtitle: str = "", icon: str = "check") -> None:
        self._empty_title = title
        self._empty_subtitle = subtitle
        self._empty_icon = icon
        self.viewport().update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        model = self.model()
        if model is None or model.rowCount() > 0 or not self._empty_title:
            return

        viewport = self.viewport()
        width = viewport.width()
        height = viewport.height()
        if width <= 0 or height <= 0:
            return

        painter = QPainter(viewport)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        cx = width / 2.0
        cy = height / 2.0 - 12.0
        circle = QRectF(cx - 22, cy - 62, 44, 44)

        painter.setPen(QPen(self._theme.color(self._theme.accent, 0.35), 1.0))
        painter.setBrush(self._theme.color(self._theme.accent, 0.12))
        painter.drawEllipse(circle)

        if self._empty_icon == "search":
            painter.setPen(
                QPen(
                    self._theme.color(self._theme.accent_text),
                    2.2,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(cx - 9, cy - 52, 15, 15))
            painter.drawLine(QPointF(cx + 4, cy - 39), QPointF(cx + 11, cy - 32))
        elif self._empty_icon == "busy":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.color(self._theme.accent_text))
            for offset in (-8.0, 0.0, 8.0):
                painter.drawEllipse(QPointF(cx + offset, cy - 40), 2.4, 2.4)
        else:
            painter.setPen(
                QPen(
                    self._theme.color(self._theme.accent_text),
                    2.4,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(QPointF(cx - 8, cy - 40), QPointF(cx - 2, cy - 34))
            painter.drawLine(QPointF(cx - 2, cy - 34), QPointF(cx + 10, cy - 48))

        title_font = QFont(self.font())
        if title_font.pointSizeF() > 0:
            title_font.setPointSizeF(title_font.pointSizeF() + 1.5)
        else:  # pragma: no cover - fuentes en píxeles
            title_font.setPixelSize(15)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.setPen(QColor(self._theme.text))
        painter.drawText(
            QRectF(0, cy - 4, width, 24),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            self._empty_title,
        )

        if self._empty_subtitle:
            subtitle_font = QFont(self.font())
            if subtitle_font.pointSizeF() > 0:
                subtitle_font.setPointSizeF(max(8.5, subtitle_font.pointSizeF() - 0.5))
            else:  # pragma: no cover - fuentes en píxeles
                subtitle_font.setPixelSize(12)
            painter.setFont(subtitle_font)
            painter.setPen(QColor(self._theme.muted))
            painter.drawText(
                QRectF(0, cy + 20, width, 22),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                self._empty_subtitle,
            )

        painter.end()


class UpdateTabPanel(QWidget):
    """Pestaña de actualizaciones con tabla izquierda y tarjeta de detalle derecha."""

    holdToggleRequested = Signal(object, bool)
    revertRequested = Signal(str)
    openUrlRequested = Signal(str)

    def __init__(
        self,
        theme: Theme,
        section_title: str = "PAQUETES POR ACTUALIZAR",
        parent=None,
    ):
        super().__init__(parent)
        self.theme = theme
        self._section_title = section_title
        self._external_enabled = True
        self._build_ui()
        self.update_details()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(8)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 1)
        self.splitter = splitter

        # --------------------------------------------------------------
        # Panel izquierdo: tabla general de paquetes.
        # --------------------------------------------------------------
        left = QWidget(splitter)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(2, 2, 2, 2)
        left_layout.setSpacing(4)
        left_title = QLabel(self._section_title, left)
        left_title.setObjectName("sectionTitle")
        left_layout.addWidget(left_title)

        self.view = UpdateTableView(self.theme, left)
        left_layout.addWidget(self.view, 1)
        splitter.addWidget(left)

        # --------------------------------------------------------------
        # Panel derecho: tarjeta detallada del paquete seleccionado.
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

        details_scroll = QScrollArea(right)
        details_scroll.setObjectName("detailScroll")
        details_scroll.setFrameShape(QFrame.Shape.NoFrame)
        details_scroll.setWidgetResizable(True)
        details_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        details_scroll.setStyleSheet("QScrollArea#detailScroll { background: transparent; }")
        details_scroll.viewport().setStyleSheet("background: transparent;")

        details_body = QWidget(details_scroll)
        details_body.setStyleSheet("background: transparent;")
        body_layout = QVBoxLayout(details_body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(8)

        self.package_desc = QLabel(
            "Elige un paquete de la lista para ver su información detallada.",
            details_body,
        )
        self.package_desc.setObjectName("detailDescription")
        self.package_desc.setWordWrap(True)
        body_layout.addWidget(self.package_desc)

        self.version_summary = VersionSummaryCard(
            "VERSIÓN ACTUAL",
            "VERSIÓN NUEVA",
            "versionOld",
            "versionCurrent",
            details_body,
        )
        self.current_version = self.version_summary.left_label
        self.new_version = self.version_summary.right_label
        body_layout.addWidget(self.version_summary)

        details_title = QLabel("INFORMACIÓN DETALLADA", details_body)
        details_title.setObjectName("sectionTitle")
        body_layout.addWidget(details_title)

        info_card = QFrame(details_body)
        info_card.setObjectName("detailInfoCard")
        grid = QGridLayout(info_card)
        grid.setContentsMargins(12, 8, 12, 8)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(5)
        grid.setColumnStretch(1, 1)

        self.source_value = self._add_detail_row(grid, 0, "Origen", info_card)
        self.arch_value = self._add_detail_row(grid, 1, "Arquitectura", info_card)
        self.size_value = self._add_detail_row(grid, 2, "Descarga", info_card)
        self.state_value = self._add_detail_row(grid, 3, "Estado", info_card)
        self.extra_value = self._add_detail_row(grid, 4, "Detalles", info_card)
        self.url_value = self._add_detail_row(grid, 5, "Página web", info_card)
        body_layout.addWidget(info_card)
        body_layout.addStretch(1)

        details_scroll.setWidget(details_body)
        right_layout.addWidget(details_scroll, 1)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)

        self.hold_toggle_btn = QPushButton("Mantener", right)
        self.hold_toggle_btn.setIcon(line_icon("lock", self.theme.muted))
        self.hold_toggle_btn.setIconSize(QSize(16, 16))
        self.hold_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hold_toggle_btn.clicked.connect(self._on_hold_clicked)
        actions_row.addWidget(self.hold_toggle_btn, 1)

        self.revert_btn = QPushButton("Ver en Revertir", right)
        self.revert_btn.setIcon(line_icon("downgrade", self.theme.muted))
        self.revert_btn.setIconSize(QSize(16, 16))
        self.revert_btn.setToolTip(
            "Buscar versiones anteriores en caché para este paquete"
        )
        self.revert_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.revert_btn.clicked.connect(self._on_revert_clicked)
        actions_row.addWidget(self.revert_btn, 1)
        right_layout.addLayout(actions_row)

        self.open_url_btn = QPushButton("Abrir página del paquete", right)
        self.open_url_btn.setProperty("variant", "primary")
        self.open_url_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_url_btn.clicked.connect(self._on_open_url_clicked)
        right_layout.addWidget(self.open_url_btn)

        splitter.addWidget(right)
        splitter.setSizes([780, 390])
        root.addWidget(splitter, 1)

    def _add_detail_row(
        self, grid: QGridLayout, row: int, label_text: str, parent: QWidget
    ) -> QLabel:
        key_label = QLabel(label_text, parent)
        key_label.setObjectName("detailKey")
        key_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        value_label = QLabel("—", parent)
        value_label.setObjectName("detailValue")
        value_label.setWordWrap(True)
        value_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(key_label, row, 0)
        grid.addWidget(value_label, row, 1)
        return value_label

    def current_item(self):
        model = self.view.model()
        selection = self.view.selectionModel()
        if model is None or selection is None:
            return None
        rows = selection.selectedRows()
        if not rows:
            return None
        source_index = model.mapToSource(rows[0])
        return source_index.data(Qt.ItemDataRole.UserRole)

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.view.set_theme(theme)
        self.revert_btn.setIcon(line_icon("downgrade", theme.muted))
        item = self.current_item()
        icon_name = "unlock" if item is not None and item.held else "lock"
        self.hold_toggle_btn.setIcon(line_icon(icon_name, theme.muted))
        self.update()

    def set_external_enabled(self, enabled: bool) -> None:
        self._external_enabled = bool(enabled)
        self.update_details()

    def update_details(self, *_args) -> None:
        item = self.current_item()
        if item is None:
            self.package_name.setText("Selecciona un paquete")
            self.package_desc.setText(
                "Elige un paquete de la lista para ver su información detallada."
            )
            self.version_summary.set_versions("—", "—")
            self.source_value.setText("—")
            self.arch_value.setText("—")
            self.size_value.setText("—")
            self.state_value.setText("—")
            self.state_value.setToolTip("")
            self.extra_value.setText("—")
            self.url_value.setText("—")
            self.hold_toggle_btn.setText("Mantener")
            self.hold_toggle_btn.setIcon(line_icon("lock", self.theme.muted))
            self.hold_toggle_btn.setEnabled(False)
            self.revert_btn.setEnabled(False)
            self.open_url_btn.setEnabled(False)
            return

        self.package_name.setText(item.name)
        self.package_desc.setText(item.description or "Sin descripción disponible.")
        self.version_summary.set_versions(item.current, item.new)

        if item.kind == "aur":
            self.source_value.setText("aur (Arch User Repository)")
        else:
            self.source_value.setText(f"{item.source} (Repositorio oficial)")

        self.arch_value.setText(item.arch or "x86_64")
        if item.size_human:
            self.size_value.setText(item.size_human)
        elif item.kind == "aur":
            self.size_value.setText("Compilación local (PKGBUILD)")
        else:
            self.size_value.setText("—")

        if item.held:
            self.state_value.setText("EN ESPERA (excluido con --ignore)")
            self.state_value.setToolTip("")
        elif item.out_of_date:
            self.state_value.setText("AUR OBSOLETO (desactualizado en AUR)")
            self.state_value.setToolTip(
                "Marcado como out-of-date en el AUR: ya existe una versión más "
                "reciente pendiente de que el mantenedor actualice el paquete."
            )
        else:
            self.state_value.setText("Pendiente de actualizar")
            self.state_value.setToolTip("")

        if item.kind == "aur":
            parts = []
            if item.votes is not None:
                parts.append(f"{item.votes} votos")
            if item.popularity is not None:
                parts.append(f"popularidad {item.popularity:.2f}")
            maintainer = item.extra.get("maintainer") if item.extra else None
            if maintainer:
                parts.append(f"mantenedor: {maintainer}")
            self.extra_value.setText(" · ".join(parts) if parts else "Paquete de AUR")
        else:
            tool = (item.extra.get("tool") if item.extra else None) or "checkupdates"
            self.extra_value.setText(f"Detectado con {tool}")

        clean_url = (item.url or "").replace("https://", "").replace("http://", "")
        self.url_value.setText(clean_url or "—")

        if item.held:
            self.hold_toggle_btn.setText("Liberar")
            self.hold_toggle_btn.setIcon(line_icon("unlock", self.theme.muted))
        else:
            self.hold_toggle_btn.setText("Mantener")
            self.hold_toggle_btn.setIcon(line_icon("lock", self.theme.muted))

        self.hold_toggle_btn.setEnabled(self._external_enabled)
        self.revert_btn.setEnabled(self._external_enabled)
        self.open_url_btn.setEnabled(bool(item.url))

    def _on_hold_clicked(self) -> None:
        item = self.current_item()
        if item is not None:
            self.holdToggleRequested.emit(item, not item.held)

    def _on_revert_clicked(self) -> None:
        item = self.current_item()
        if item is not None:
            self.revertRequested.emit(item.name)

    def _on_open_url_clicked(self) -> None:
        item = self.current_item()
        if item is not None and item.url:
            self.openUrlRequested.emit(item.url)

    # --- Delegación a la tabla para compatibilidad --------------------
    def selectRow(self, row: int) -> None:
        self.view.selectRow(row)

    def sortByColumn(self, column: int, order: Qt.SortOrder) -> None:
        self.view.sortByColumn(column, order)

    def model(self):
        return self.view.model()

    def selectionModel(self):
        return self.view.selectionModel()

    def isColumnHidden(self, column: int) -> bool:
        return self.view.isColumnHidden(column)

    def setColumnHidden(self, column: int, hide: bool) -> None:
        self.view.setColumnHidden(column, hide)
