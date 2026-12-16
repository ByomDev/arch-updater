"""Tests del terminal embebido (PTY + pyte) sin pantalla."""

import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("XDG_CONFIG_HOME", tempfile.mkdtemp(prefix="archupdater-term-"))

try:
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    from archupdater.ui.terminal import PYTE_AVAILABLE, EmbeddedTerminal
except Exception:  # pragma: no cover - PySide6 no instalado
    QApplication = None
    PYTE_AVAILABLE = False
    EmbeddedTerminal = None

needs_qt = unittest.skipIf(QApplication is None, "PySide6 no está instalado")
needs_pyte = unittest.skipIf(not PYTE_AVAILABLE, "python-pyte no está instalado")


def pump_until(predicate, timeout_ms: int = 6000) -> bool:
    """Ejecuta el bucle de Qt hasta que ``predicate`` sea verdadero o venza."""
    loop = QEventLoop()
    poll = QTimer()
    poll.setInterval(40)

    def check() -> None:
        if predicate():
            loop.quit()

    poll.timeout.connect(check)
    poll.start()
    QTimer.singleShot(timeout_ms, loop.quit)
    if not predicate():
        loop.exec()
    poll.stop()
    return bool(predicate())


@needs_qt
@needs_pyte
class EmbeddedTerminalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.terminal = EmbeddedTerminal(shell="/bin/sh")
        self.terminal.resize(700, 320)
        self.terminal.show()

    def tearDown(self):
        self.terminal.stop()
        self.terminal.close()

    def test_shell_starts_and_has_size(self):
        self.assertTrue(self.terminal.start())
        self.assertTrue(self.terminal.is_alive())
        self.assertGreaterEqual(self.terminal._screen.columns, 20)
        self.assertGreaterEqual(self.terminal._screen.lines, 5)

    def test_command_output_is_rendered(self):
        self.assertTrue(self.terminal.start())
        self.terminal.send_command("echo HOLA_TERMINAL_123")
        self.assertTrue(
            pump_until(
                lambda: "HOLA_TERMINAL_123"
                in "\n".join(self.terminal._screen.display)
            )
        )

    def test_exit_detected(self):
        self.assertTrue(self.terminal.start())
        self.terminal.send_command("exit")
        self.assertTrue(pump_until(lambda: not self.terminal.is_alive()))

    def test_restart(self):
        self.terminal.start()
        self.assertTrue(self.terminal.is_alive())
        self.terminal.restart()
        self.assertTrue(self.terminal.is_alive())

    def test_resize_updates_screen(self):
        self.terminal.start()
        before = (self.terminal._screen.columns, self.terminal._screen.lines)
        self.terminal.resize(480, 220)
        self.app.processEvents()
        after = (self.terminal._screen.columns, self.terminal._screen.lines)
        self.assertNotEqual(before, after)

    def test_typing_is_sent_to_shell(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self.terminal.start()
        self.terminal.setFocus()
        QTest.keyClicks(self.terminal, "echo TECLEADO_456")
        QTest.keyClick(self.terminal, Qt.Key_Return)
        self.assertTrue(
            pump_until(
                lambda: "TECLEADO_456" in "\n".join(self.terminal._screen.display)
            )
        )

    def test_scrollback_is_kept(self):
        self.terminal.start()
        self.terminal.send_command("seq 1 80")
        self.assertTrue(pump_until(lambda: self.terminal._doc_scroll_lines > 0))
        self.assertGreater(self.terminal.verticalScrollBar().maximum(), 0)
        self.assertTrue(self.terminal._screen.scrollback)

    def test_no_trailing_empty_block(self):
        """La pantalla no debe añadir una fila vacía que recorte la primera."""
        self.terminal.start()
        self.terminal.send_command("echo SIN_BLOQUE_EXTRA")
        self.assertTrue(
            pump_until(
                lambda: "SIN_BLOQUE_EXTRA"
                in "\n".join(self.terminal._screen.display)
            )
        )
        self.app.processEvents()
        expected = len(self.terminal._screen.scrollback) + self.terminal._screen.lines
        self.assertEqual(self.terminal.document().blockCount(), expected)


@needs_qt
@needs_pyte
class EmbeddedUpgradeTests(unittest.TestCase):
    """La orden de actualización se ejecuta dentro del terminal."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_run_command_uses_embedded_terminal(self):
        from unittest.mock import patch

        from archupdater.ui.main_window import MainWindow

        window = MainWindow(auto_refresh=False, start_terminal=False)
        terminal = window.terminal
        terminal.resize(700, 320)
        terminal.show()
        try:
            terminal.start()
            self.assertTrue(terminal.is_alive())

            with patch.object(window, "refresh") as refresh:
                window._run_command(["echo", "HOLA_CMD"], needs_sudo=False)
                self.assertTrue(window._upgrade_running)
                self.assertIsNotNone(window._marker)
                # El temporizador de la ventana detecta el marcador y refresca.
                self.assertTrue(pump_until(lambda: not window._upgrade_running, 8000))
                self.assertEqual(refresh.call_count, 1)
                self.assertIsNone(window._marker)
            self.assertIn(
                "HOLA_CMD",
                "\n".join(terminal._screen.display),
            )
        finally:
            terminal.stop()
            window.close()


if __name__ == "__main__":
    unittest.main()
