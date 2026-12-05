"""Web 访问密钥（含自定义永久密钥）的单元测试。"""
import tempfile
import time
import unittest
from pathlib import Path

from mcbot import webauth


class WebAuthTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old = webauth.AUTH_FILE
        webauth.AUTH_FILE = Path(self._tmp.name) / "web_auth.json"
        self.addCleanup(setattr, webauth, "AUTH_FILE", self._old)

    def test_no_record(self):
        self.assertIsNone(webauth.read())
        self.assertIsNone(webauth.permanent())
        self.assertFalse(webauth.is_permanent("anything"))
        self.assertFalse(webauth.validate("anything"))
        self.assertEqual(webauth.remaining(), 0)

    def test_permanent_only_key(self):
        webauth.set_permanent("Home-Key-2026")
        self.assertEqual(webauth.permanent(), "Home-Key-2026")
        self.assertIsNone(webauth.current())          # 没有临时密钥
        self.assertTrue(webauth.validate("homekey2026"))
        self.assertTrue(webauth.validate("HOME-KEY-2026"))
        self.assertFalse(webauth.validate("homekey2027"))

    def test_permanent_key_survives_regenerate(self):
        webauth.set_permanent("my-permanent")
        first = webauth.generate()
        self.assertTrue(webauth.validate(first["key"]))
        self.assertTrue(webauth.validate("mypermanent"))
        second = webauth.generate()
        self.assertFalse(webauth.validate(first["key"]))
        self.assertTrue(webauth.validate(second["key"]))
        self.assertEqual(webauth.permanent(), "my-permanent")

    def test_temp_expiry_does_not_affect_permanent(self):
        webauth.set_permanent("永久密钥")
        record = webauth.generate()
        record["expires_at"] = time.time() - 1
        webauth._write(record)
        self.assertIsNone(webauth.current())
        self.assertTrue(webauth.validate("永久密钥"))
        self.assertFalse(webauth.validate(record["key"]))
        self.assertEqual(webauth.remaining(), 0)

    def test_clear_permanent_keeps_temp(self):
        webauth.set_permanent("secret-key")
        record = webauth.generate()
        self.assertTrue(webauth.clear_permanent())
        self.assertIsNone(webauth.permanent())
        self.assertFalse(webauth.validate("secret-key"))
        self.assertTrue(webauth.validate(record["key"]))
        self.assertFalse(webauth.clear_permanent())

    def test_temp_key_still_works_with_permanent_set(self):
        webauth.set_permanent("permanent-one")
        record = webauth.generate()
        self.assertTrue(webauth.validate(record["key"]))
        self.assertIsNone(webauth.renew("permanent-one"))
        self.assertIsNotNone(webauth.renew(record["key"]))

    def test_rejects_too_short_or_empty(self):
        for bad in ("", "   ", "abc", "a b c"):
            with self.assertRaises(ValueError):
                webauth.set_permanent(bad)

    def test_rejects_too_long(self):
        with self.assertRaises(ValueError):
            webauth.set_permanent("x" * (webauth.PERMANENT_MAX + 1))

    def test_normalization_collapses_spaces_and_dashes(self):
        webauth.set_permanent("  Home Key 2026  ")
        self.assertTrue(webauth.validate("home-key-2026"))
        self.assertTrue(webauth.validate("HOMEKEY2026"))

    def test_legacy_record_without_permanent_field(self):
        now = time.time()
        webauth._write({"key": "AAAA-BBBB-CCCC", "created_at": now,
                        "expires_at": now + 60, "ttl": 600})
        self.assertIsNone(webauth.permanent())
        self.assertTrue(webauth.validate("aaaabbbbcccc"))

    def test_clear_permanent_removes_file_when_no_temp(self):
        webauth.set_permanent("only-permanent")
        self.assertTrue(webauth.clear_permanent())
        self.assertIsNone(webauth.read())
        self.assertFalse(webauth.AUTH_FILE.exists())


if __name__ == "__main__":
    unittest.main()
