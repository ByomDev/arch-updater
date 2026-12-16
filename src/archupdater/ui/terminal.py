"""Terminal embebido en la ventana (PTY + emulador VT).

Ejecuta el shell del usuario (zsh por defecto) dentro de un pseudo-terminal y
renderiza la salida con `pyte`, de modo que `sudo` puede pedir la contraseña y
los procesos interactivos (pacman, yay, git…) funcionan sin abrir otra ventana.

El widget es de solo lectura para el ratón (permite seleccionar y copiar), pero
reenvía las pulsaciones de teclado al PTY, así que se puede escribir en él como
en cualquier terminal.
"""

from __future__ import annotations

import codecs
import fcntl
import os
import pty
import shutil
import signal
import struct
import subprocess
import termios
import time
from collections import deque

from PySide6.QtCore import QRectF, QSocketNotifier, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainterPath,
    QRegion,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import QTextEdit

from .terminal_palette import TerminalPalette, load_terminal_palette

try:  # pragma: no cover - depende del entorno
    import pyte
except ImportError:  # pragma: no cover
    pyte = None

PYTE_AVAILABLE = pyte is not None

_CTRL_KEYS = {
    Qt.Key_A: b"\x01",
    Qt.Key_B: b"\x02",
    Qt.Key_C: b"\x03",
    Qt.Key_D: b"\x04",
    Qt.Key_E: b"\x05",
    Qt.Key_F: b"\x06",
    Qt.Key_G: b"\x07",
    Qt.Key_H: b"\x08",
    Qt.Key_I: b"\x09",
    Qt.Key_J: b"\x0a",
    Qt.Key_K: b"\x0b",
    Qt.Key_L: b"\x0c",
    Qt.Key_M: b"\x0d",
    Qt.Key_N: b"\x0e",
    Qt.Key_O: b"\x0f",
    Qt.Key_P: b"\x10",
    Qt.Key_Q: b"\x11",
    Qt.Key_R: b"\x12",
    Qt.Key_S: b"\x13",
    Qt.Key_T: b"\x14",
    Qt.Key_U: b"\x15",
    Qt.Key_V: b"\x16",
    Qt.Key_W: b"\x17",
    Qt.Key_X: b"\x18",
    Qt.Key_Y: b"\x19",
    Qt.Key_Z: b"\x1a",
    Qt.Key_BracketLeft: b"\x1b",
    Qt.Key_Backslash: b"\x1c",
    Qt.Key_BracketRight: b"\x1d",
    Qt.Key_AsciiCircum: b"\x1e",
    Qt.Key_Underscore: b"\x1f",
    Qt.Key_Space: b"\x00",
    Qt.Key_2: b"\x00",
    Qt.Key_6: b"\x1e",
    Qt.Key_Minus: b"\x1f",
}

_SPECIAL_KEYS = {
    Qt.Key_Up: b"\x1b[A",
    Qt.Key_Down: b"\x1b[B",
    Qt.Key_Right: b"\x1b[C",
    Qt.Key_Left: b"\x1b[D",
    Qt.Key_Home: b"\x1b[H",
    Qt.Key_End: b"\x1b[F",
    Qt.Key_Insert: b"\x1b[2~",
    Qt.Key_Delete: b"\x1b[3~",
    Qt.Key_PageUp: b"\x1b[5~",
    Qt.Key_PageDown: b"\x1b[6~",
    Qt.Key_F1: b"\x1bOP",
    Qt.Key_F2: b"\x1bOQ",
    Qt.Key_F3: b"\x1bOR",
    Qt.Key_F4: b"\x1bOS",
    Qt.Key_F5: b"\x1b[15~",
    Qt.Key_F6: b"\x1b[17~",
    Qt.Key_F7: b"\x1b[18~",
    Qt.Key_F8: b"\x1b[19~",
    Qt.Key_F9: b"\x1b[20~",
    Qt.Key_F10: b"\x1b[21~",
    Qt.Key_F11: b"\x1b[23~",
    Qt.Key_F12: b"\x1b[24~",
}


if PYTE_AVAILABLE:

    class ScrollbackScreen(pyte.Screen):
        """Screen de pyte que guarda las líneas que salen por arriba."""

        def __init__(self, columns: int, lines: int, max_scrollback: int = 4000):
            self.scrollback: deque = deque(maxlen=max_scrollback)
            self.scrolled_total = 0
            super().__init__(columns, lines)

        def index(self) -> None:  # noqa: D102 - API de pyte
            top, bottom = self.margins or pyte.screens.Margins(0, self.lines - 1)
            if self.cursor.y == bottom:
                self.scrollback.append(self.buffer[top])
                self.scrolled_total += 1
            super().index()


class EmbeddedTerminal(QTextEdit):
    """Terminal interactivo dentro de un QTextEdit de solo lectura."""

    shell_exited = Signal(int)

    MAX_SCROLLBACK = 4000

    def __init__(
        self,
        shell: str | None = None,
        parent=None,
        palette: TerminalPalette | None = None,
        border_color: str | None = None,
    ):
        super().__init__(parent)
        if not isinstance(shell, str) or not shell:
            shell = os.environ.get("SHELL") or "/bin/sh"
        self._palette = palette or load_terminal_palette()
        self._border_color = border_color or self._palette.border

        self.setObjectName("embedded-terminal")
        self.setReadOnly(True)
        self.setAcceptRichText(False)
        self.setUndoRedoEnabled(False)
        self.setLineWrapMode(QTextEdit.NoWrap)
        self.setFrameShape(QTextEdit.NoFrame)
        # pyte ya ajusta las líneas al ancho del terminal. Un scroll
        # horizontal aquí solo taparía la última fila y rompería la geometría.
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.StrongFocus)
        self._apply_terminal_stylesheet()

        font = QFont(self._palette.font_family)
        font.setStyleHint(QFont.Monospace)
        font.setFixedPitch(True)
        font.setPointSizeF(self._palette.font_size)
        self.setFont(font)
        self.document().setDocumentMargin(self._palette.padding)

        self._shell = shell
        self._pid: int | None = None
        self._process: subprocess.Popen | None = None
        self._fd: int | None = None
        self._notifier: QSocketNotifier | None = None
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")

        self._screen = None
        self._stream = None
        self._cols = 80
        self._rows = 24

        self._screen_start = 0
        self._doc_scroll_lines = 0
        self._scroll_rendered = 0
        self._format_cache: dict[tuple, QTextCharFormat] = {}

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(16)
        self._render_timer.timeout.connect(self._render)

        self._pending: list[bytes] = []

        if PYTE_AVAILABLE:
            self._create_screen()
        else:
            self.setPlainText(
                "El terminal embebido necesita el paquete python-pyte.\n\n"
                "Instálalo con:  sudo pacman -S python-pyte"
            )

    # ------------------------------------------------------------------
    # Ciclo de vida
    # ------------------------------------------------------------------
    def _apply_terminal_stylesheet(self) -> None:
        self.setStyleSheet(
            "#embedded-terminal {"
            f" background-color: {self._palette.background};"
            f" color: {self._palette.foreground};"
            f" border: 1px solid {self._border_color};"
            " border-radius: 10px;"
            f" selection-background-color: {self._palette.selection_background};"
            f" selection-color: {self._palette.selection_foreground};"
            "}"
        )

    def set_border_color(self, color: str | None) -> None:
        self._border_color = color or self._palette.border
        self._apply_terminal_stylesheet()

    def is_available(self) -> bool:
        return PYTE_AVAILABLE

    def is_alive(self) -> bool:
        return self._fd is not None and self._pid is not None

    def start(self) -> bool:
        """Arranca el shell dentro de un PTY. Idempotente."""
        if not PYTE_AVAILABLE or self.is_alive():
            return self.is_alive()

        self._resize_screen()

        env = os.environ.copy()
        env["TERM"] = "xterm-256color"
        env["COLORTERM"] = "truecolor"
        env.setdefault("LANG", "C.UTF-8")
        home = os.path.expanduser("~")

        master, slave = pty.openpty()
        try:
            fcntl.ioctl(
                master,
                termios.TIOCSWINSZ,
                struct.pack("HHHH", self._rows, self._cols, 0, 0),
            )
            # `setsid --ctty` crea la sesión y asigna este PTY como terminal de
            # control (necesario para que sudo pueda pedir la contraseña). Al
            # ser un binario de util-linux, el proceso hijo no ejecuta Python
            # entre fork y exec, así que es seguro en una app con hilos Qt.
            setsid = shutil.which("setsid")
            if setsid:
                command = [setsid, "--ctty", self._shell, "-i"]
                process = subprocess.Popen(
                    command,
                    stdin=slave,
                    stdout=slave,
                    stderr=slave,
                    close_fds=True,
                    env=env,
                    cwd=home,
                )
                pid = process.pid
            else:  # pragma: no cover - util-linux siempre está en Arch
                pid, master = self._spawn_with_forkpty(master, slave, env, home)
                process = None
        except Exception:
            os.close(master)
            os.close(slave)
            raise
        finally:
            try:
                os.close(slave)
            except OSError:
                pass

        self._pid = pid
        self._process = process
        self._fd = master
        os.set_blocking(master, False)
        self._notifier = QSocketNotifier(master, QSocketNotifier.Read, self)
        self._notifier.activated.connect(self._on_readable)
        self._decoder.reset()
        self._apply_winsize()
        # Si el shell tarda en pintar el prompt, no dejamos el comando colgado.
        QTimer.singleShot(800, self._flush_pending)
        return True

    def _spawn_with_forkpty(self, master: int, slave: int, env: dict, home: str):
        """Respaldo para sistemas sin `setsid` (no ocurre en Arch)."""
        os.close(master)
        pid, fd = os.forkpty()
        if pid == 0:  # pragma: no cover - proceso hijo
            try:
                os.chdir(home)
                os.execvpe(self._shell, [self._shell, "-i"], env)
            except BaseException:
                os._exit(127)
        return pid, fd

    def stop(self) -> None:
        if self._notifier is not None:
            self._notifier.setEnabled(False)
            self._notifier.deleteLater()
            self._notifier = None
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
        process = self._process
        pid = self._pid
        self._pid = None
        self._process = None
        if pid is not None:
            # El shell es líder de sesión y de grupo (setsid), así que
            # matamos el grupo completo para no dejar sudo/pacman colgados.
            try:
                os.killpg(pid, signal.SIGHUP)
            except (ProcessLookupError, PermissionError):
                try:
                    os.kill(pid, signal.SIGHUP)
                except ProcessLookupError:
                    pass
        if process is not None:
            try:
                process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                try:
                    if pid is not None:
                        os.killpg(pid, signal.SIGKILL)
                    else:
                        process.kill()
                except (ProcessLookupError, PermissionError, OSError):
                    try:
                        process.kill()
                    except OSError:
                        pass
                try:
                    process.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    pass
        elif pid is not None:
            for _ in range(20):
                try:
                    reaped, _ = os.waitpid(pid, os.WNOHANG)
                except (ChildProcessError, OSError):
                    reaped = pid
                if reaped:
                    break
                time.sleep(0.01)
            else:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    os.waitpid(pid, 0)
                except (ChildProcessError, OSError):
                    pass

    def restart(self) -> None:
        self.stop()
        self._reset_view()
        self.start()

    def _reset_view(self) -> None:
        if not PYTE_AVAILABLE:
            return
        self._create_screen()
        self.clear()
        self._screen_start = 0
        self._doc_scroll_lines = 0
        self._scroll_rendered = 0
        self._render()

    # ------------------------------------------------------------------
    # Entrada de usuario
    # ------------------------------------------------------------------
    def send_command(self, line: str) -> None:
        """Escribe una orden en el shell (como si la tecleases)."""
        payload = (line.rstrip("\r\n") + "\r").encode("utf-8")
        if self.is_alive():
            self._write(payload)
        else:
            self._pending.append(payload)
            self.start()
        self.setFocus()

    def send_text(self, text: str) -> None:
        if self.is_alive():
            self._write(text.encode("utf-8"))
        self.setFocus()

    def _flush_pending(self) -> None:
        if not self.is_alive() or not self._pending:
            return
        pending, self._pending = self._pending, []
        for payload in pending:
            self._write(payload)

    def _write(self, data: bytes) -> None:
        if self._fd is None:
            return
        try:
            os.write(self._fd, data)
        except OSError:
            pass

    def keyPressEvent(self, event) -> None:
        if not self.is_alive():
            super().keyPressEvent(event)
            return

        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        shift = bool(mods & Qt.ShiftModifier)
        alt = bool(mods & Qt.AltModifier)

        # Copiar / pegar como en una terminal normal.
        if ctrl and shift and key == Qt.Key_C:
            self.copy()
            return
        if ctrl and shift and key == Qt.Key_V:
            self._paste_clipboard()
            return
        if shift and key == Qt.Key_Insert:
            self._paste_clipboard()
            return

        sequence: bytes | None = None
        if key in (Qt.Key_Return, Qt.Key_Enter):
            sequence = b"\r"
        elif key == Qt.Key_Backspace:
            sequence = b"\x7f"
        elif key == Qt.Key_Tab:
            sequence = b"\t"
        elif key == Qt.Key_Backtab:
            sequence = b"\x1b[Z"
        elif key == Qt.Key_Escape:
            sequence = b"\x1b"
        elif key in _SPECIAL_KEYS:
            sequence = _SPECIAL_KEYS[key]
        elif ctrl and key in _CTRL_KEYS:
            sequence = _CTRL_KEYS[key]
        elif alt and event.text():
            sequence = b"\x1b" + event.text().encode("utf-8")
        elif event.text() and not ctrl:
            sequence = event.text().encode("utf-8")

        if sequence is not None:
            self._write(sequence)
            event.accept()
            return
        event.ignore()

    def _paste_clipboard(self) -> None:
        text = self.clipboard().text()
        if text:
            self._write(text.replace("\r\n", "\r").encode("utf-8"))

    # ------------------------------------------------------------------
    # Lectura del PTY
    # ------------------------------------------------------------------
    def _on_readable(self) -> None:
        if self._fd is None:
            return
        try:
            data = os.read(self._fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""

        if not data:
            self._on_eof()
            return

        text = self._decoder.decode(data)
        if text:
            self._stream.feed(text)
            self._schedule_render()
            if self._pending:
                # El shell ya ha arrancado y ha escrito algo: enviamos lo que
                # estuviera esperando (p. ej. el comando de actualización).
                QTimer.singleShot(0, self._flush_pending)

    def _on_eof(self) -> None:
        process = self._process
        status = -1
        if self._notifier is not None:
            self._notifier.setEnabled(False)
            self._notifier.deleteLater()
            self._notifier = None
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
        self._pid = None
        self._process = None
        if process is not None:
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                pass
            code = process.poll()
            if code is not None:
                status = code
        if self._screen is not None:
            self._stream.feed(
                "\r\n\x1b[33m[El terminal se ha cerrado. "
                "Usa «Reiniciar terminal» para abrir otro.]\x1b[0m\r\n"
            )
            self._schedule_render()
        self.shell_exited.emit(status)

    # ------------------------------------------------------------------
    # Tamaño y PTY
    # ------------------------------------------------------------------
    def _compute_size(self) -> tuple[int, int]:
        metrics = self.fontMetrics()
        char_width = max(1, metrics.horizontalAdvance("M"))
        line_height = max(1, metrics.lineSpacing())
        # Margen del documento + un pequeño colchón para que las filas de pyte
        # quepan exactamente y no haya scroll vertical con la pantalla vacía.
        margin = int(self.document().documentMargin()) * 2
        width = max(self.viewport().width(), self.width()) - margin - 6
        height = max(self.viewport().height(), self.height()) - margin - 8
        # Mientras el cajón está cerrado el terminal permanece oculto y Qt no
        # le asigna el tamaño definitivo (se queda en 100x120). Si el shell
        # arranca ahí, programas como fastfetch se dibujan para 20x5 y luego
        # quedan rotos al desplegar el panel. Usamos el tamaño del contenedor,
        # que sí conocemos, para arrancar ya con las dimensiones definitivas.
        parent = self.parentWidget()
        if parent is not None and not self.isVisible():
            width = max(width, parent.width() - margin - 6)
            height = max(height, parent.height() - margin - 8)
        cols = max(20, min(400, width // char_width))
        rows = max(5, min(200, height // line_height))
        return cols, rows

    def _create_screen(self) -> None:
        cols, rows = self._compute_size()
        self._cols, self._rows = cols, rows
        self._screen = ScrollbackScreen(cols, rows, self.MAX_SCROLLBACK)
        self._stream = pyte.Stream(self._screen)

    def _resize_screen(self) -> None:
        if not PYTE_AVAILABLE:
            return
        cols, rows = self._compute_size()
        if (cols, rows) == (self._cols, self._rows):
            return
        self._cols, self._rows = cols, rows
        if self._screen is not None:
            # pyte.Screen.resize espera (filas, columnas).
            self._screen.resize(rows, cols)
        self._apply_winsize()
        self._rebuild()

    def _apply_winsize(self) -> None:
        if self._fd is None:
            return
        try:
            fcntl.ioctl(
                self._fd,
                termios.TIOCSWINSZ,
                struct.pack("HHHH", self._rows, self._cols, 0, 0),
            )
        except OSError:
            pass

    def resizeEvent(self, event) -> None:  # noqa: N802 - API de Qt
        super().resizeEvent(event)
        self._apply_rounded_mask()
        if PYTE_AVAILABLE:
            self._resize_screen()

    def _apply_rounded_mask(self) -> None:
        """Redondea el widget para que el fondo oscuro no invada la tarjeta."""
        if self.width() <= 0 or self.height() <= 0:
            return
        path = QPainterPath()
        path.addRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 9.5, 9.5
        )
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------
    def _schedule_render(self) -> None:
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _rebuild(self) -> None:
        if not PYTE_AVAILABLE or self._screen is None:
            return
        self.clear()
        self._screen_start = 0
        self._doc_scroll_lines = 0
        self._scroll_rendered = max(
            0, self._screen.scrolled_total - len(self._screen.scrollback)
        )
        self._render()

    def _render(self) -> None:
        if not PYTE_AVAILABLE or self._screen is None:
            return
        self._render_timer.stop()

        scrollbar = self.verticalScrollBar()
        previous = scrollbar.value()
        at_bottom = previous >= scrollbar.maximum() - 4

        document = self.document()
        cursor = QTextCursor(document)

        # 1) Líneas nuevas del scrollback (se añaden antes del bloque visible).
        available = list(self._screen.scrollback)
        total = self._screen.scrolled_total
        base = total - len(available)
        start = max(self._scroll_rendered, base)
        if start < total:
            cursor.setPosition(self._screen_start)
            for absolute in range(start, total):
                self._insert_line(cursor, available[absolute - base])
            inserted = cursor.position() - self._screen_start
            self._screen_start += inserted
            self._doc_scroll_lines += total - start
            self._scroll_rendered = total

        # 2) Recorta el scrollback del documento si se pasa del límite.
        excess = self._doc_scroll_lines - self.MAX_SCROLLBACK
        if excess > 0:
            end_block = document.findBlockByNumber(excess)
            if end_block.isValid():
                cursor.setPosition(0)
                cursor.setPosition(end_block.position(), QTextCursor.KeepAnchor)
                removed = cursor.selectionEnd() - cursor.selectionStart()
                cursor.removeSelectedText()
                self._screen_start = max(0, self._screen_start - removed)
                self._doc_scroll_lines -= excess

        # 3) Sustituye el bloque de la pantalla visible.
        cursor.setPosition(self._screen_start)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        for row in range(self._screen.lines):
            self._insert_line(
                cursor,
                self._screen.buffer[row],
                cursor_row=row,
                newline=row < self._screen.lines - 1,
            )

        # 4) Mantén la posición del scroll.
        wanted_policy = (
            Qt.ScrollBarAsNeeded if self._doc_scroll_lines else Qt.ScrollBarAlwaysOff
        )
        if self.verticalScrollBarPolicy() != wanted_policy:
            self.setVerticalScrollBarPolicy(wanted_policy)
        if self._doc_scroll_lines == 0:
            # Sin historial: muestra la pantalla desde arriba (como un terminal
            # recién abierto), sin desplazarla por las filas vacías de abajo.
            scrollbar.setValue(0)
        elif at_bottom:
            scrollbar.setValue(scrollbar.maximum())
        else:
            scrollbar.setValue(min(previous, scrollbar.maximum()))

    def _insert_line(
        self,
        cursor: QTextCursor,
        line,
        cursor_row: int | None = None,
        newline: bool = True,
    ) -> None:
        columns = self._screen.columns
        cursor_y = self._screen.cursor.y
        cursor_x = -1 if self._screen.cursor.hidden else self._screen.cursor.x

        x = 0
        while x < columns:
            is_cursor = cursor_row == cursor_y and x == cursor_x
            key = self._format_key(line[x], is_cursor)
            start = x
            while x < columns:
                is_cursor_next = cursor_row == cursor_y and x == cursor_x
                if self._format_key(line[x], is_cursor_next) != key:
                    break
                x += 1
            text = "".join(line[i].data for i in range(start, x))
            cursor.insertText(text, self._format(key))
        if newline:
            cursor.insertBlock()

    def _format_key(self, char, is_cursor: bool) -> tuple:
        fg = self._resolve_color(char.fg, self._palette.foreground)
        bg = self._resolve_color(char.bg, self._palette.background)
        if char.reverse:
            fg, bg = bg, fg
        if is_cursor:
            fg, bg = self._palette.cursor_text, self._palette.cursor
        return (
            fg,
            bg,
            bool(char.bold),
            bool(char.italics),
            bool(char.underscore),
            bool(char.strikethrough),
        )

    def _format(self, key: tuple) -> QTextCharFormat:
        cached = self._format_cache.get(key)
        if cached is not None:
            return cached
        fg, bg, bold, italics, underline, strike = key
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(fg))
        fmt.setBackground(QColor(bg))
        if bold:
            fmt.setFontWeight(QFont.Bold)
        if italics:
            fmt.setFontItalic(True)
        if underline:
            fmt.setFontUnderline(True)
        if strike:
            fmt.setFontStrikeOut(True)
        self._format_cache[key] = fmt
        return fmt

    def _resolve_color(self, name: str, default: str) -> str:
        if not name or name == "default":
            return default
        if name.startswith("#"):
            return name
        color = self._palette.ansi.get(name)
        if color:
            return color
        if len(name) == 6:
            try:
                int(name, 16)
            except ValueError:
                return default
            return "#" + name
        return default
