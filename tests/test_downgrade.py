"""Tests de la búsqueda de versiones anteriores en la caché local."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from archupdater.services.downgrade import (
    build_downgrade_command,
    collect_downgrades,
    default_cache_locations,
    parse_installed,
    scan_cache,
)


def touch(directory: Path, name: str) -> Path:
    path = directory / name
    path.write_bytes(b"paquete simulado")
    return path


class CacheParserTests(unittest.TestCase):
    def test_scan_excludes_signatures_debug_and_foreign_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            touch(directory, "firefox-141.0-1-x86_64.pkg.tar.zst")
            touch(directory, "firefox-142.0-1-x86_64.pkg.tar.zst")
            touch(directory, "firefox-141.0-1-x86_64.pkg.tar.zst.sig")
            touch(directory, "firefox-debug-141.0-1-x86_64.pkg.tar.zst")
            touch(directory, "linux-6.16-1-x86_64.pkg.tar.zst")
            touch(directory, "notas.txt")

            packages, errors = scan_cache([(directory, "pacman")])

        self.assertEqual(errors, [])
        found = {(package.name, package.version) for package in packages}
        self.assertEqual(
            found,
            {
                ("firefox", "141.0-1"),
                ("firefox", "142.0-1"),
                ("linux", "6.16-1"),
            },
        )

    def test_epoch_and_any_architecture(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            touch(directory, "paquete-1:2.0-1-any.pkg.tar.zst")
            report = collect_downgrades(
                locations=[(directory, "pacman")],
                installed={"paquete": "1:2.1-1"},
            )

        self.assertEqual(report.errors, [])
        self.assertEqual(report.total, 1)
        candidate = report.candidates[0]
        self.assertEqual(candidate.name, "paquete")
        self.assertEqual(candidate.installed, "1:2.1-1")
        self.assertEqual(candidate.versions[0].version, "1:2.0-1")
        self.assertEqual(candidate.versions[0].arch, "any")


class DowngradeCollectionTests(unittest.TestCase):
    def test_only_previous_versions_and_newest_first(self):
        with tempfile.TemporaryDirectory() as pacman_tmp, tempfile.TemporaryDirectory() as yay_tmp:
            pacman = Path(pacman_tmp)
            yay = Path(yay_tmp)
            touch(pacman, "firefox-142.0-1-x86_64.pkg.tar.zst")
            touch(pacman, "firefox-141.0-1-x86_64.pkg.tar.zst")
            touch(pacman, "linux-6.16-1-x86_64.pkg.tar.zst")
            touch(pacman, "no-instalado-9.0-1-x86_64.pkg.tar.zst")
            touch(yay, "firefox-140.0-1-x86_64.pkg.tar.zst")
            touch(yay, "firefox-141.0-1-x86_64.pkg.tar.zst")

            report = collect_downgrades(
                locations=[(pacman, "pacman"), (yay, "yay")],
                installed={"firefox": "142.0-1", "linux": "6.16-1"},
            )

        self.assertEqual(report.errors, [])
        self.assertEqual(report.total, 1)
        self.assertEqual(report.version_count, 2)
        candidate = report.candidates[0]
        self.assertEqual(candidate.name, "firefox")
        self.assertEqual(
            [package.version for package in candidate.versions],
            ["141.0-1", "140.0-1"],
        )
        # La versión duplicada se conserva una sola vez y prioriza pacman.
        self.assertEqual(candidate.versions[0].source, "pacman")
        self.assertEqual(candidate.versions[1].source, "yay")

    def test_equal_and_newer_cache_versions_are_not_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            touch(directory, "firefox-142.0-1-x86_64.pkg.tar.zst")
            touch(directory, "firefox-143.0-1-x86_64.pkg.tar.zst")
            report = collect_downgrades(
                locations=[(directory, "pacman")],
                installed={"firefox": "142.0-1"},
            )

        self.assertEqual(report.total, 0)
        self.assertEqual(report.version_count, 0)

    def test_missing_cache_directory_is_ignored(self):
        report = collect_downgrades(
            locations=[(Path("/ruta/que-no-existe"), "pacman")],
            installed={},
        )
        self.assertEqual(report.errors, [])
        self.assertEqual(report.total, 0)

    def test_parse_installed(self):
        text = "firefox 142.0-1\nalsa-card-profiles 1:1.6.11-1\nlinea-sin-version\n"
        self.assertEqual(
            parse_installed(text),
            {"firefox": "142.0-1", "alsa-card-profiles": "1:1.6.11-1"},
        )

    def test_build_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = touch(Path(tmp), "firefox-141.0-1-x86_64.pkg.tar.zst")
            packages, _errors = scan_cache([(Path(tmp), "pacman")])

        self.assertEqual(
            build_downgrade_command(packages[0]),
            ["pacman", "-U", str(path)],
        )

    def test_only_packages_with_previous_versions_are_included(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            touch(directory, "firefox-141.0-1-x86_64.pkg.tar.zst")
            report = collect_downgrades(
                locations=[(directory, "pacman")],
                installed={"linux": "6.16.1-1", "firefox": "142.0-1", "zzz": "1.0-1"},
            )

        self.assertEqual(report.total, 1)
        self.assertEqual(
            [candidate.name for candidate in report.candidates],
            ["firefox"],
        )

    def test_paru_cache_packages_are_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            touch(directory, "aur-pkg-1.0-1-any.pkg.tar.zst")
            report = collect_downgrades(
                locations=[(directory, "paru")],
                installed={"aur-pkg": "1.1-1"},
            )

        self.assertEqual(report.total, 1)
        self.assertEqual(report.candidates[0].versions[0].source, "paru")

    def test_default_locations_include_yay_and_paru(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "yay" / "paquete-yay").mkdir(parents=True)
            (cache / "paru" / "clone" / "paquete-paru").mkdir(parents=True)
            with patch.dict(os.environ, {"XDG_CACHE_HOME": str(cache)}):
                locations = default_cache_locations()

        found = {path: source for path, source in locations}
        self.assertEqual(found[cache / "yay"], "yay")
        self.assertEqual(found[cache / "yay" / "paquete-yay"], "yay")
        self.assertEqual(found[cache / "paru" / "clone"], "paru")
        self.assertEqual(found[cache / "paru" / "clone" / "paquete-paru"], "paru")


if __name__ == "__main__":
    unittest.main()
