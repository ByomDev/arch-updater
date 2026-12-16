"""Tests de los servicios de repos y AUR con datos simulados."""

import unittest
from unittest.mock import patch

from archupdater.services import aur as aur_module
from archupdater.services import repo as repo_module
from archupdater.services.sync_db import RepoPackage
from archupdater.services.util import CommandResult


class RepoServicesTests(unittest.TestCase):
    @patch.object(repo_module, "load_sync_packages")
    @patch.object(repo_module, "run")
    @patch.object(repo_module, "have", return_value=True)
    def test_parse_and_metadata(self, _have, fake_run, fake_load):
        fake_run.return_value = CommandResult(
            ["checkupdates"],
            0,
            "firefox 141.0-1 -> 142.0-1\nlinux 6.16.1-1 -> 6.17.1-1\n",
            "",
        )
        fake_load.return_value = {
            "firefox": RepoPackage(
                name="firefox",
                version="142.0-1",
                repo="extra",
                description="Navegador",
                url="https://www.mozilla.org/firefox/",
                arch="x86_64",
                csize=100,
            ),
            "linux": RepoPackage(
                name="linux",
                version="6.17.1-1",
                repo="core",
                description="Kernel",
                arch="x86_64",
            ),
        }

        items, errors = repo_module.get_repo_updates({"linux"})
        self.assertEqual(errors, [])
        self.assertEqual(len(items), 2)
        firefox = next(item for item in items if item.name == "firefox")
        linux = next(item for item in items if item.name == "linux")
        self.assertEqual(firefox.repo, "extra")
        self.assertEqual(firefox.current, "141.0-1")
        self.assertEqual(firefox.new, "142.0-1")
        self.assertIn("/extra/x86_64/firefox/", firefox.url)
        self.assertFalse(firefox.held)
        self.assertTrue(linux.held)
        self.assertEqual(linux.source, "core")

    @patch.object(repo_module, "run")
    @patch.object(repo_module, "have", return_value=False)
    def test_no_pacman(self, _have, _fake_run):
        items, errors = repo_module.get_repo_updates()
        self.assertEqual(items, [])
        self.assertTrue(errors)


class AurServicesTests(unittest.TestCase):
    @patch.object(aur_module, "fetch_aur_info")
    @patch.object(aur_module, "get_foreign_packages")
    def test_update_detected(self, fake_foreign, fake_info):
        fake_foreign.return_value = {"paquete": "1.0-1", "igual": "2.0-1"}
        fake_info.return_value = {
            "paquete": {
                "Name": "paquete",
                "Version": "1.1-1",
                "Description": "Un paquete",
                "NumVotes": 42,
                "Popularity": 1.5,
            },
            "igual": {
                "Name": "igual",
                "Version": "2.0-1",
                "Description": "Sin cambios",
                "NumVotes": 1,
                "Popularity": 0.1,
            },
        }

        items, errors = aur_module.get_aur_updates({"paquete"})
        self.assertEqual(errors, [])
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item.name, "paquete")
        self.assertEqual(item.current, "1.0-1")
        self.assertEqual(item.new, "1.1-1")
        self.assertTrue(item.held)
        self.assertEqual(item.source, "aur")
        self.assertEqual(item.votes, 42)

    @patch.object(aur_module, "fetch_aur_info")
    @patch.object(aur_module, "get_foreign_packages")
    def test_network_error(self, fake_foreign, fake_info):
        fake_foreign.return_value = {"paquete": "1.0-1"}
        fake_info.side_effect = OSError("sin red")
        items, errors = aur_module.get_aur_updates()
        self.assertEqual(items, [])
        self.assertTrue(errors)


class StatusPersistenceTests(unittest.TestCase):
    def test_write_and_read_status_roundtrip(self):
        import tempfile
        from pathlib import Path

        from archupdater.models import UpdateItem
        from archupdater.services.checker import Report
        from archupdater.services.status import read_status, write_status

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "status.json"
            original = Report(
                items=[
                    UpdateItem(
                        name="firefox",
                        kind="repo",
                        repo="extra",
                        current="141.0-1",
                        new="142.0-1",
                        url="https://archlinux.org/packages/extra/x86_64/firefox/",
                        description="Navegador",
                        arch="x86_64",
                        size=1024,
                        held=False,
                    )
                ],
                errors=["aviso de prueba"],
                generated_at=1700000000.0,
                tools={"pacman": True, "aur_helper": "yay"},
            )
            write_status(original, path)
            restored = read_status(path)
            self.assertIsNotNone(restored)
            self.assertEqual(restored.total, 1)
            self.assertEqual(restored.items[0].name, "firefox")
            self.assertEqual(restored.items[0].new, "142.0-1")
            self.assertEqual(restored.errors, ["aviso de prueba"])
            self.assertEqual(restored.tools.get("aur_helper"), "yay")


if __name__ == "__main__":
    unittest.main()
