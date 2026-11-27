import configparser
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from install_bond import HID_SERVICE, install, replace_private, usb_address


class KeyboardBondTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.storage = Path(temp.name)
        self.host = "00:11:22:33:44:55"
        self.peer = "D3:12:34:51:78:90"
        self.wireless = usb_address(bytes.fromhex("9078503412d3"))
        (self.storage / self.host).mkdir()
        self.keys = {
            "address_type": 1,
            "ltk_central": {"value": "ab" * 16, "rand": "00" * 8, "ediv": 7,
                            "authenticated": True},
            "irk": {"value": "cd" * 16},
        }

    def write(self, alias):
        install(self.host, self.peer, alias, self.keys, storage=self.storage)

    def test_refresh_both_without_overwriting_wireless_identity(self):
        self.assertEqual(self.wireless, "D3:12:34:50:78:90")
        path = self.storage / self.host / self.wireless / "info"
        path.parent.mkdir()
        path.write_text("[General]\nServices=existing;\n[IdentityResolvingKey]\nKey=original\n")
        self.write(self.wireless)
        self.write(self.wireless)
        for addr in (self.peer, self.wireless):
            record = self.storage / self.host / addr / "info"
            info = configparser.ConfigParser()
            info.read(record)
            self.assertEqual(info["LongTermKey"]["Key"], "AB" * 16)
            self.assertEqual(info["General"]["Services"].count(HID_SERVICE), 1)
            self.assertEqual(record.stat().st_mode & 0o777, 0o600)
            if addr == self.wireless:
                self.assertEqual(info["IdentityResolvingKey"]["Key"], "original")
                self.assertIn("existing;", info["General"]["Services"])

    def test_single_identity_and_missing_address(self):
        for raw in (bytes(6), bytes([255]) * 6, b""):
            self.assertIsNone(usb_address(raw))
        for alias in (None, self.peer):
            self.write(alias)
        self.assertEqual(len(list(self.storage.rglob("info"))), 1)

    def test_failed_second_install_restores_first_record(self):
        self.write(None)
        path = self.storage / self.host / self.peer / "info"
        original = path.read_bytes()
        self.keys["ltk_central"]["value"] = "ef" * 16

        def fail_second(target, data):
            if target.parent.name == self.wireless:
                raise OSError("simulated write error")
            replace_private(target, data)

        with patch("install_bond.replace_private", side_effect=fail_second):
            with self.assertRaises(OSError):
                self.write(self.wireless)
        self.assertEqual(path.read_bytes(), original)
