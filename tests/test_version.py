"""Tests del comparador de versiones."""

import unittest

from archupdater.version import _vercmp_fallback


class VersionTests(unittest.TestCase):
    def assert_cmp(self, a: str, b: str, expected: int) -> None:
        self.assertEqual(_vercmp_fallback(a, b), expected, f"{a} vs {b}")
        self.assertEqual(_vercmp_fallback(b, a), -expected, f"{b} vs {a}")

    def test_equal(self):
        self.assert_cmp("1.0", "1.0", 0)
        self.assert_cmp("2024.01", "2024.1", 0)
        self.assert_cmp("1.0_1", "1.0.1", 0)

    def test_simple(self):
        self.assert_cmp("1.0", "1.1", -1)
        self.assert_cmp("1.10", "1.9", 1)
        self.assert_cmp("2.0", "10.0", -1)

    def test_pkgrel(self):
        self.assert_cmp("1.0-1", "1.0-2", -1)
        self.assert_cmp("1.0-10", "1.0-9", 1)

    def test_epoch(self):
        self.assert_cmp("2.0", "1:1.0", -1)
        self.assert_cmp("1:2.0", "1:1.0", 1)

    def test_alpha_suffix(self):
        self.assert_cmp("1.0rc1", "1.0", -1)
        self.assert_cmp("1.0.1", "1.0", 1)
        self.assert_cmp("1.0a", "1.0b", -1)
        self.assert_cmp("1.0alpha", "1.0beta", -1)

    def test_numeric_beats_alpha(self):
        self.assert_cmp("1.0a", "1.0.1", -1)


if __name__ == "__main__":
    unittest.main()
