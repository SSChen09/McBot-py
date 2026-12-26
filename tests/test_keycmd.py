"""游戏内私聊内置命令（get / xy / creat / listkey / help）的单元测试。"""

import tempfile
import unittest
from pathlib import Path

from mcbot import keycmd, messages, webauth


class ParseTests(unittest.TestCase):
    def test_known_commands(self):
        self.assertEqual(keycmd.parse_command("get"), ("get", ""))
        self.assertEqual(keycmd.parse_command(" GET "), ("get", ""))
        self.assertEqual(keycmd.parse_command("xy ABCD-EFGH-JKLM"),
                         ("xy", "ABCD-EFGH-JKLM"))
        self.assertEqual(keycmd.parse_command("creat"), ("creat", ""))
        self.assertEqual(keycmd.parse_command("Create"), ("creat", ""))
        self.assertEqual(keycmd.parse_command("listkey"), ("listkey", ""))
        self.assertEqual(keycmd.parse_command("help"), ("help", ""))
        self.assertEqual(keycmd.parse_command(" /HELP "), ("help", ""))
        self.assertEqual(keycmd.parse_command("info"), ("info", ""))
        self.assertEqual(keycmd.parse_command(" /INFO "), ("info", ""))
        self.assertEqual(keycmd.parse_command("ping"), ("ping", ""))
        self.assertEqual(keycmd.parse_command(" PING Steve "), ("ping", "Steve"))
        self.assertEqual(keycmd.parse_command("/ping  Steve  extra"),
                         ("ping", "Steve"))

    def test_unknown_commands(self):
        self.assertIsNone(keycmd.parse_command("hello"))
        self.assertIsNone(keycmd.parse_command("getaway"))
        self.assertIsNone(keycmd.parse_command("creature"))
        self.assertIsNone(keycmd.parse_command(""))


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old = webauth.AUTH_FILE
        webauth.AUTH_FILE = Path(self._tmp.name) / "web_auth.json"
        self.addCleanup(setattr, webauth, "AUTH_FILE", self._old)
        self.replies = []

    def make_handler(self, cooldown=0.0):
        return keycmd.KeyCommandHandler(cooldown=cooldown)

    def reply(self, text, log_text=""):
        self.replies.append(text)

    def test_no_masters_is_ignored_with_hint(self):
        handled = self.make_handler().handle(
            "Owner", "get", [], self.reply)
        self.assertFalse(handled)
        self.assertEqual(self.replies, [messages.text("keycmd.no_masters")])

    def test_non_master_is_ignored(self):
        handled = self.make_handler().handle(
            "Stranger", "get", ["Owner"], self.reply)
        self.assertFalse(handled)
        self.assertEqual(self.replies, [])

    def test_creat_generates_new_temporary_key(self):
        webauth.set_permanent("my-permanent")
        old = webauth.generate()
        handled = self.make_handler().handle(
            "Owner", "creat", ["Owner"], self.reply)
        self.assertTrue(handled)
        self.assertEqual(len(self.replies), 1)
        record = webauth.current()
        self.assertIsNotNone(record)
        self.assertNotEqual(record["key"], old["key"])
        self.assertIn(record["key"], self.replies[0])
        self.assertFalse(webauth.validate(old["key"]))
        self.assertTrue(webauth.validate("my-permanent"))

    def test_create_alias(self):
        handled = self.make_handler().handle(
            "Owner", "create", ["Owner"], self.reply)
        self.assertTrue(handled)
        self.assertIsNotNone(webauth.current())

    def test_listkey_shows_all_available_keys(self):
        webauth.set_permanent("my-permanent")
        record = webauth.generate()
        handled = self.make_handler().handle(
            "Owner", "listkey", ["Owner"], self.reply)
        self.assertTrue(handled)
        self.assertEqual(len(self.replies), 1)
        self.assertIn(record["key"], self.replies[0])
        self.assertIn("my-permanent", self.replies[0])

    def test_listkey_without_temporary_key(self):
        webauth.set_permanent("my-permanent")
        self.make_handler().handle("Owner", "listkey", ["Owner"], self.reply)
        self.assertIn("my-permanent", self.replies[0])
        self.assertNotIn("{", self.replies[0])

    def test_listkey_without_any_key(self):
        self.make_handler().handle("Owner", "listkey", ["Owner"], self.reply)
        self.assertEqual(self.replies, [messages.text("keycmd.list_none")])

    def test_cooldown_swallows_repeated_command(self):
        handler = self.make_handler(cooldown=60.0)
        handler.handle("Owner", "creat", ["Owner"], self.reply)
        handler.handle("Owner", "creat", ["Owner"], self.reply)
        self.assertEqual(len(self.replies), 1)

    def test_xy_renews_temporary_key(self):
        record = webauth.generate()
        handled = self.make_handler().handle(
            "Owner", f"xy {record['key']}", ["Owner"], self.reply)
        self.assertTrue(handled)
        self.assertIsNotNone(webauth.current())

    def test_help_sends_all_builtin_commands_in_one_message(self):
        handled = self.make_handler().handle(
            "Owner", "help", ["Owner"], self.reply)
        self.assertTrue(handled)
        self.assertEqual(len(self.replies), 1)
        joined = self.replies[0]
        for command in ("get", "xy", "creat", "listkey", "sethome", "goto",
                        "delhome", "listhome", "guard", "unguard",
                        "command", "info", "ping", "help"):
            self.assertIn(command, joined)
        self.assertNotIn("{", joined)
        self.assertNotIn("\n", joined)
        self.assertLessEqual(len(joined), 256)

    def test_info_uses_status_provider(self):
        handled = self.make_handler().handle(
            "Owner", "info", ["Owner"], self.reply,
            status_provider=lambda: "TPS 20.0 · MSPT 50ms")
        self.assertTrue(handled)
        self.assertEqual(self.replies, ["TPS 20.0 · MSPT 50ms"])

    def test_info_without_provider_reports_unavailable(self):
        handled = self.make_handler().handle(
            "Owner", "info", ["Owner"], self.reply)
        self.assertTrue(handled)
        self.assertEqual(self.replies,
                         [messages.text("keycmd.info_unavailable")])

    def test_ping_lists_all_players(self):
        players = [
            {"name": "Alice", "ping": 12},
            {"name": "Bob", "ping": 98},
            {"name": "Carol", "ping": None},
        ]
        handled = self.make_handler().handle(
            "Owner", "ping", ["Owner"], self.reply,
            ping_provider=lambda: players)
        self.assertTrue(handled)
        self.assertEqual(len(self.replies), 1)
        text = self.replies[0]
        self.assertIn("3 人", text)
        self.assertIn("Alice 12ms", text)
        self.assertIn("Bob 98ms", text)
        self.assertIn("Carol 未知", text)

    def test_ping_single_player(self):
        players = [{"name": "Alice", "ping": 12}]
        handler = self.make_handler()
        handled = handler.handle(
            "Owner", "ping alice", ["Owner"], self.reply,
            ping_provider=lambda: players)
        self.assertTrue(handled)
        self.assertIn("Alice", self.replies[0])
        self.assertIn("12ms", self.replies[0])
        self.replies.clear()
        handled = handler.handle(
            "Owner", "ping Nobody", ["Owner"], self.reply,
            ping_provider=lambda: players)
        self.assertTrue(handled)
        self.assertEqual(
            self.replies,
            [messages.text("keycmd.ping_player_missing", name="Nobody")])

    def test_ping_empty_and_unavailable(self):
        handler = self.make_handler()
        handler.handle("Owner", "ping", ["Owner"], self.reply,
                       ping_provider=lambda: [])
        self.assertEqual(self.replies, [messages.text("keycmd.ping_empty")])
        self.replies.clear()
        handler.handle("Owner", "ping", ["Owner"], self.reply)
        self.assertEqual(self.replies,
                         [messages.text("keycmd.ping_unavailable")])
        self.replies.clear()

        def boom():
            raise RuntimeError("账号不在线")

        handler.handle("Owner", "ping", ["Owner"], self.reply,
                       ping_provider=boom)
        self.assertEqual(self.replies,
                         [messages.text("keycmd.ping_unavailable")])

    def test_help_requires_master(self):
        handled = self.make_handler().handle(
            "Stranger", "help", ["Owner"], self.reply)
        self.assertFalse(handled)
        self.assertEqual(self.replies, [])


if __name__ == "__main__":
    unittest.main()
