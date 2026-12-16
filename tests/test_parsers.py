"""Tests de los parsers de pacman/checkupdates y de las DB de sync."""

import unittest

from archupdater.services.repo import parse_upgrade_lines
from archupdater.services.sync_db import package_page_url, parse_desc

DESC_SAMPLE = """%NAME%
firefox

%VERSION%
142.0-1

%DESC%
Standalone web browser from mozilla.org

%CSIZE%
73400320

%ARCH%
x86_64

%URL%
https://www.mozilla.org/firefox/
"""


class ParserTests(unittest.TestCase):
    def test_parse_upgrade_lines(self):
        output = (
            "firefox 141.0-1 -> 142.0-1\n"
            "linux 6.16.1.arch1-1 -> 6.17.1.arch1-1\n"
            "warning: algo raro\n"
        )
        self.assertEqual(
            list(parse_upgrade_lines(output)),
            [
                ("firefox", "141.0-1", "142.0-1"),
                ("linux", "6.16.1.arch1-1", "6.17.1.arch1-1"),
            ],
        )

    def test_parse_upgrade_lines_empty(self):
        self.assertEqual(list(parse_upgrade_lines("")), [])

    def test_parse_desc(self):
        fields = parse_desc(DESC_SAMPLE)
        self.assertEqual(fields["NAME"], ["firefox"])
        self.assertEqual(fields["VERSION"], ["142.0-1"])
        self.assertEqual(fields["ARCH"], ["x86_64"])
        self.assertIn("Standalone", fields["DESC"][0])

    def test_package_page_url(self):
        self.assertEqual(
            package_page_url("extra", "x86_64", "firefox"),
            "https://archlinux.org/packages/extra/x86_64/firefox/",
        )
        self.assertEqual(
            package_page_url("?", "", "raro"),
            "https://archlinux.org/packages/?q=raro",
        )


if __name__ == "__main__":
    unittest.main()
