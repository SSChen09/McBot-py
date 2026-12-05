"""私聊 command 指令的单元测试。"""
from __future__ import annotations

import threading
import unittest

from mcbot.chat_command import (
    MAX_CHARS,
    MAX_LINES,
    USAGE,
    ChatCommandService,
    clean_text,
    parse_command,
)


class ParseCommandTest(unittest.TestCase):
    def test_variants(self):
        self.assertEqual(parse_command("command list"), "list")
        self.assertEqual(parse_command("command: list"), "list")
        self.assertEqual(parse_command("COMMAND tp 1 2 3"), "tp 1 2 3")
        self.assertEqual(parse_command("/command list"), "list")
        self.assertEqual(parse_command("  command   gamemode creative  "),
                         "gamemode creative")

    def test_empty_and_usage(self):
        self.assertEqual(parse_command("command"), "")
        self.assertEqual(parse_command("command   "), "")
        self.assertEqual(parse_command("command:"), "")

    def test_not_a_command(self):
        self.assertIsNone(parse_command("commands"))
        self.assertIsNone(parse_command("commander"))
        self.assertIsNone(parse_command("hello command list"))
        self.assertIsNone(parse_command(""))

    def test_clean_text_strips_codes(self):
        self.assertEqual(clean_text("§aHello§r \x1b[1mworld\x1b[0m"), "Hello world")


class ChatCommandServiceTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.replies = []
        self.svc = ChatCommandService(auto_flush=False)

    def handle(self, content, sender="Owner", masters=("Owner",)):
        return self.svc.handle(
            "Bot", sender, content, masters,
            send_command=self.sent.append,
            reply=lambda text, log_text="": self.replies.append(text),
        )

    def test_executes_and_forwards_feedback(self):
        self.assertTrue(self.handle("command list"))
        self.assertEqual(self.sent, ["list"])
        self.svc.on_chat("Bot", "在线玩家：Alice, Bob")
        self.svc.on_chat("Bot", "[Server] > 服务器公告")
        self.svc.on_chat("Bot", "<Alice> hello")            # 公共聊天
        self.svc.on_chat("Bot", "你悄悄对 Alice 说：hi")      # 自己发出的私聊
        self.svc.on_chat("Bot", "Alice 悄悄对你说：hi")       # 收到的私聊
        self.svc.on_chat("Bot", "Alice > hi")                # disguised chat
        self.svc._flush("Bot")
        self.assertEqual(
            self.replies[-1],
            "喵～/list → 在线玩家：Alice, Bob | [Server] > 服务器公告")

    def test_no_feedback(self):
        self.assertTrue(self.handle("command tp 0 64 0"))
        self.svc._flush("Bot")
        self.assertIn("已执行", self.replies[-1])
        self.assertIn("/tp 0 64 0", self.replies[-1])

    def test_non_master_is_ignored(self):
        self.assertFalse(self.handle("command list", sender="Stranger"))
        self.assertEqual(self.sent, [])
        self.assertEqual(self.replies, [])

    def test_usage_prompt(self):
        self.assertTrue(self.handle("command"))
        self.assertEqual(self.replies, [USAGE])
        self.assertEqual(self.sent, [])

    def test_private_commands_blocked(self):
        self.assertTrue(self.handle("command tell Alice hi"))
        self.assertEqual(self.sent, [])
        self.assertIn("不能执行私聊类指令", self.replies[-1])

    def test_leading_slash_is_stripped(self):
        self.assertTrue(self.handle("command /gamemode creative"))
        self.assertEqual(self.sent, ["gamemode creative"])

    def test_cooldown_swallows_rapid_repeats(self):
        self.assertTrue(self.handle("command list"))
        self.assertTrue(self.handle("command list"))
        self.assertEqual(self.sent, ["list"])

    def test_feedback_is_truncated(self):
        self.assertTrue(self.handle("command at"))
        self.svc.on_chat("Bot", "x" * 400)
        self.svc._flush("Bot")
        self.assertLessEqual(len(self.replies[-1]), MAX_CHARS)

    def test_feedback_keeps_last_lines(self):
        self.assertTrue(self.handle("command list"))
        for i in range(MAX_LINES + 3):
            self.svc.on_chat("Bot", f"第 {i} 行")
        self.svc._flush("Bot")
        self.assertEqual(self.replies[-1].count(" | "), MAX_LINES - 1)

    def test_cancel_drops_pending(self):
        self.assertTrue(self.handle("command list"))
        self.svc.cancel("Bot")
        self.svc._flush("Bot")
        self.assertEqual(self.replies, [])

    def test_new_command_finishes_previous(self):
        self.assertTrue(self.handle("command list"))
        self.svc.on_chat("Bot", "第一行")
        with_sleep = self.svc
        with_sleep.cooldown = 0.0
        self.assertTrue(self.handle("command seed"))
        self.assertIn("/list → 第一行", self.replies[0])
        self.svc.on_chat("Bot", "第二行")
        self.svc._flush("Bot")
        self.assertEqual(self.replies[-1], "喵～/seed → 第二行")

    def test_auto_flush_timer(self):
        svc = ChatCommandService(capture_seconds=0.05)
        sent = []
        replies = []
        done = threading.Event()

        def reply(text, log_text=""):
            replies.append(text)
            done.set()

        self.assertTrue(svc.handle(
            "Bot", "Owner", "command list", ("Owner",),
            send_command=sent.append, reply=reply))
        svc.on_chat("Bot", "在线玩家：Alice")
        self.assertTrue(done.wait(2.0))
        self.assertEqual(replies[-1], "喵～/list → 在线玩家：Alice")


if __name__ == "__main__":
    unittest.main()
