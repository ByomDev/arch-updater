"""Tests del almacén de paquetes en espera."""

import json
import tempfile
import unittest
from pathlib import Path

from archupdater.services.holds import HoldsStore


class HoldsTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.path = Path(self.tempdir.name) / "holds.json"
        self.store = HoldsStore(self.path)

    def tearDown(self):
        self.tempdir.cleanup()

    def test_empty(self):
        self.assertEqual(self.store.load(), set())

    def test_add_remove(self):
        self.store.add("firefox")
        self.store.add("linux")
        self.assertEqual(self.store.load(), {"firefox", "linux"})

        self.store.remove("firefox")
        self.assertEqual(self.store.load(), {"linux"})

    def test_toggle(self):
        self.assertTrue(self.store.toggle("firefox"))
        self.assertEqual(self.store.load(), {"firefox"})
        self.assertFalse(self.store.toggle("firefox"))
        self.assertEqual(self.store.load(), set())

    def test_file_format(self):
        self.store.save({"b", "a"})
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["holds"], ["a", "b"])

    def test_corrupt_file(self):
        self.path.write_text("{no es json", encoding="utf-8")
        self.assertEqual(self.store.load(), set())

    def test_unicode_names(self):
        self.store.add("paquete-ñ")
        self.assertEqual(self.store.load(), {"paquete-ñ"})


if __name__ == "__main__":
    unittest.main()
