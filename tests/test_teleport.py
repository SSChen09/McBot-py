"""私聊 sethome / goto / delhome / listhome 传送流程测试（不连接服务器）。"""
from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcbot.teleport import (  # noqa: E402
    HomeStore,
    TeleportService,
    format_home_list,
    parse_command,
)


class Recorder:
    def __init__(self) -> None:
        self.commands = []
        self.replies = []
        self.logs = []

    def send(self, command: str) -> None:
        self.commands.append(command)

    def reply(self, text: str, log_text: str = "") -> None:
        self.replies.append(text)

    def log(self, text: str) -> None:
        self.logs.append(text)


class TeleportServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = HomeStore(Path(self._tmp.name) / "home.json")
        self.services = []

    def tearDown(self) -> None:
        for service in self.services:
            service.shutdown()
        self._tmp.cleanup()

    def make_service(self, **kwargs) -> TeleportService:
        defaults = dict(
            timeout_tpa=2.0, timeout_home=2.0, timeout_accept=2.0,
            timeout_saving=0.05, return_delay=0.05, cooldown=0.0)
        defaults.update(kwargs)
        service = TeleportService(self.store, **defaults)
        self.services.append(service)
        return service

    def wait_until(self, predicate, timeout: float = 2.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.01)
        return predicate()

    def test_sethome_then_goto_round_trip(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "sethome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, ["tpa Steve"])
        self.assertEqual(self.store.slot_for("Bot", "家"), 1)

        service.on_teleport("Bot", 10.0, 64.0, 10.0)
        self.assertEqual(recorder.commands, ["tpa Steve", "sethome 家"])
        self.assertTrue(self.wait_until(
            lambda: "home home" in recorder.commands))
        self.assertTrue(any("已保存" in text for text in recorder.replies))

        goto = Recorder()
        self.assertTrue(service.handle(
            "Bot", "Steve", "goto 家", ["Steve"],
            goto.send, goto.reply, goto.log))
        self.assertEqual(goto.commands, ["home 家"])

        service.on_teleport("Bot", 10.0, 64.0, 10.0)
        self.assertEqual(goto.commands, ["home 家", "tpahere Steve"])
        service.on_chat("Bot", "Steve 已接受你的传送请求。")
        self.assertTrue(self.wait_until(
            lambda: goto.commands.count("home home") == 1))
        self.assertTrue(any("已收到你的回应" in text for text in goto.replies))

    def test_goto_unknown_name(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "goto 不存在", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, [])
        self.assertTrue(any("没有名为" in text for text in recorder.replies))

    def test_non_master_ignored(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertFalse(service.handle(
            "Bot", "Alex", "sethome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, [])
        self.assertEqual(recorder.replies, [])

    def test_empty_masters_logged(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertFalse(service.handle(
            "Bot", "Steve", "sethome 家", [],
            recorder.send, recorder.reply, recorder.log))
        self.assertTrue(any("未配置主人名单" in text for text in recorder.logs))

    def test_sethome_timeout(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_tpa=0.05)
        service.handle(
            "Bot", "Steve", "sethome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertTrue(self.wait_until(
            lambda: any("已取消" in text for text in recorder.replies)))
        self.assertEqual(recorder.commands, ["tpa Steve"])

    def test_goto_accept_timeout_returns_home(self) -> None:
        self.store.assign("Bot", "家")
        recorder = Recorder()
        service = self.make_service(timeout_accept=0.05)
        service.handle(
            "Bot", "Steve", "goto 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_teleport("Bot", 1.0, 2.0, 3.0)
        self.assertTrue(self.wait_until(
            lambda: "home home" in recorder.commands))
        self.assertTrue(any("超时" in text for text in recorder.replies))

    def test_tpa_prompt_is_not_acceptance(self) -> None:
        self.store.assign("Bot", "家")
        recorder = Recorder()
        service = self.make_service(timeout_accept=5.0)
        service.handle(
            "Bot", "Steve", "goto 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_teleport("Bot", 1.0, 2.0, 3.0)
        service.on_chat("Bot", "若想接受传送，输入/tpaccept。")
        service.on_chat("Bot", "Steve请求传送到你这里。")
        self.assertNotIn("home home", recorder.commands)

    def test_self_echo_is_not_acceptance(self) -> None:
        self.store.assign("Bot", "家")
        recorder = Recorder()
        service = self.make_service(timeout_accept=5.0)
        service.handle(
            "Bot", "Steve", "goto 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_teleport("Bot", 1.0, 2.0, 3.0)
        service.on_chat("Bot", "[我 -> Steve] 已收到你的回应，机器人正在返回出生点。")
        service.on_chat("Bot", "你悄悄对 Steve 说：已收到你的回应")
        self.assertNotIn("home home", recorder.commands)

    def test_unrelated_accept_message_is_ignored(self) -> None:
        self.store.assign("Bot", "家")
        recorder = Recorder()
        service = self.make_service(timeout_accept=5.0)
        service.handle(
            "Bot", "Steve", "goto 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_teleport("Bot", 1.0, 2.0, 3.0)
        service.on_chat("Bot", "Alex 接受了 Bob 的传送请求。")
        self.assertNotIn("home home", recorder.commands)

    def test_deny_returns_home(self) -> None:
        self.store.assign("Bot", "家")
        recorder = Recorder()
        service = self.make_service(timeout_accept=5.0)
        service.handle(
            "Bot", "Steve", "goto 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_teleport("Bot", 1.0, 2.0, 3.0)
        service.on_chat("Bot", "Steve 拒绝了你的传送请求。")
        self.assertTrue(self.wait_until(
            lambda: "home home" in recorder.commands))
        self.assertTrue(any("被拒绝" in text for text in recorder.replies))

    def test_name_lookup_is_case_insensitive_and_persisted(self) -> None:
        first = self.store.assign("Bot", "Home")
        second = self.store.assign("Bot", "home")
        self.assertEqual(first, second)
        reopened = HomeStore(self.store.path)
        self.assertEqual(reopened.slot_for("Bot", "HOME"), first)

    def test_accounts_have_separate_mappings(self) -> None:
        self.assertEqual(self.store.assign("Bot", "家"), 1)
        self.assertEqual(self.store.assign("Bot", "矿洞"), 2)
        self.assertEqual(self.store.assign("Alt", "家"), 1)
        self.assertEqual(self.store.assign("Alt", "矿洞"), 2)
        self.assertEqual(self.store.assign("Alt", "农场"), 3)

        reopened = HomeStore(self.store.path)
        self.assertEqual(reopened.snapshot("Bot"), {"家": 1, "矿洞": 2})
        self.assertEqual(reopened.snapshot("Alt"), {"家": 1, "矿洞": 2, "农场": 3})
        self.assertEqual(reopened.slot_for("Bot", "农场"), None)
        self.assertEqual(reopened.slot_for("ALT", "家"), 1)

    def test_sethome_invalid_name_is_reported(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_saving=5.0)
        service.handle(
            "Bot", "Steve", "sethome 测试", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_teleport("Bot", 1.0, 2.0, 3.0)
        self.assertEqual(recorder.commands, ["tpa Steve", "sethome 测试"])
        service.on_chat("Bot", "错误：无效的家名称！")
        self.assertTrue(any("无效的家名称" in text for text in recorder.replies))
        self.assertFalse(any("已保存" in text for text in recorder.replies))
        self.assertTrue(self.wait_until(
            lambda: "home home" in recorder.commands))

    def test_sethome_success_message_confirms_early(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_saving=5.0)
        service.handle(
            "Bot", "Steve", "sethome 测试", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_teleport("Bot", 1.0, 2.0, 3.0)
        service.on_chat("Bot", "成功设置家「测试」。")
        self.assertTrue(any("已保存" in text for text in recorder.replies))
        self.assertTrue(self.wait_until(
            lambda: "home home" in recorder.commands))

    def test_name_with_space_rejected(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "sethome 我 的 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, [])
        self.assertTrue(any("空格" in text for text in recorder.replies))

    def test_goto_server_missing_home_reports(self) -> None:
        self.store.assign("Bot", "家")
        recorder = Recorder()
        service = self.make_service(timeout_home=5.0)
        service.handle(
            "Bot", "Steve", "goto 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_chat("Bot", "错误：家「家」不存在！")
        self.assertTrue(any("服务器上没有名为" in text for text in recorder.replies))
        self.assertTrue(self.wait_until(
            lambda: "home home" in recorder.commands))

    def test_cancel_stops_pending_job(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_tpa=5.0)
        service.handle(
            "Bot", "Steve", "sethome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.cancel("Bot", "测试取消")
        service.on_teleport("Bot", 1.0, 2.0, 3.0)
        self.assertEqual(recorder.commands, ["tpa Steve"])
        self.assertTrue(any("测试取消" in text for text in recorder.logs))

    # ---- delhome / listhome ----

    def test_parse_delhome_and_listhome(self) -> None:
        self.assertEqual(parse_command("delhome 家"), ("delhome", "家"))
        self.assertEqual(parse_command("/DELHOME  矿 洞 "), ("delhome", "矿 洞"))
        self.assertEqual(parse_command("listhome"), ("listhome", ""))
        self.assertEqual(parse_command("/listhome"), ("listhome", ""))
        self.assertEqual(parse_command("delhome"), ("delhome", ""))
        self.assertIsNone(parse_command("listhomes"))

    def test_listhome_returns_saved_names_in_slot_order(self) -> None:
        self.store.assign("Bot", "矿洞")
        self.store.assign("Bot", "家")
        self.store.assign("Bot", "农场")
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "listhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, [])
        self.assertEqual(len(recorder.replies), 1)
        text = recorder.replies[0]
        self.assertIn("3 个传送点", text)
        self.assertLess(text.index("1. 矿洞"), text.index("2. 家"))
        self.assertLess(text.index("2. 家"), text.index("3. 农场"))

    def test_listhome_empty(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        service.handle(
            "Bot", "Steve", "listhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertTrue(any("还没有保存任何传送点" in text for text in recorder.replies))
        self.assertEqual(recorder.commands, [])

    def test_listhome_ignores_cooldown(self) -> None:
        recorder = Recorder()
        service = self.make_service(cooldown=60.0)
        for _ in range(3):
            service.handle(
                "Bot", "Steve", "listhome", ["Steve"],
                recorder.send, recorder.reply, recorder.log)
        self.assertEqual(len(recorder.replies), 3)

    def test_listhome_only_sees_own_account(self) -> None:
        self.store.assign("Bot", "家")
        self.store.assign("Alt", "矿洞")
        recorder = Recorder()
        service = self.make_service()
        service.handle(
            "Alt", "Steve", "listhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertIn("1. 矿洞", recorder.replies[0])
        self.assertNotIn("家", recorder.replies[0])

    def test_delhome_removes_local_and_sends_server_command(self) -> None:
        self.store.assign("Bot", "家")
        self.store.assign("Bot", "矿洞")
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "delhome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, ["delhome 家"])
        self.assertIsNone(self.store.slot_for("Bot", "家"))
        self.assertEqual(self.store.slot_for("Bot", "矿洞"), 2)
        text = recorder.replies[-1]
        self.assertIn("已删除传送点「家」", text)
        self.assertIn("2. 矿洞", text)
        reopened = HomeStore(self.store.path)
        self.assertEqual(reopened.snapshot("Bot"), {"矿洞": 2})

    def test_delhome_unknown_name_lists_remaining(self) -> None:
        self.store.assign("Bot", "家")
        recorder = Recorder()
        service = self.make_service()
        service.handle(
            "Bot", "Steve", "delhome 不存在", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertEqual(recorder.commands, [])
        self.assertTrue(any("没有名为「不存在」" in text for text in recorder.replies))
        self.assertIsNotNone(self.store.slot_for("Bot", "家"))

    def test_delhome_without_name_shows_usage(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        service.handle(
            "Bot", "Steve", "delhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertEqual(recorder.commands, [])
        self.assertTrue(any("用法" in text for text in recorder.replies))

    def test_delhome_is_case_insensitive(self) -> None:
        self.store.assign("Bot", "Home")
        recorder = Recorder()
        service = self.make_service()
        service.handle(
            "Bot", "Steve", "delhome home", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertEqual(recorder.commands, ["delhome home"])
        self.assertIsNone(self.store.slot_for("Bot", "HOME"))

    def test_delhome_send_failure_keeps_record(self) -> None:
        self.store.assign("Bot", "家")

        class FailingRecorder(Recorder):
            def send(self, command: str) -> None:
                raise ConnectionError("未连接")

        recorder = FailingRecorder()
        service = self.make_service()
        service.handle(
            "Bot", "Steve", "delhome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertIsNotNone(self.store.slot_for("Bot", "家"))
        self.assertTrue(any("失败" in text for text in recorder.replies))
        self.assertTrue(any("未连接" in text for text in recorder.logs))

    def test_delhome_blocked_while_job_active(self) -> None:
        self.store.assign("Bot", "家")
        recorder = Recorder()
        service = self.make_service(timeout_tpa=5.0)
        service.handle(
            "Bot", "Steve", "sethome 矿洞", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.handle(
            "Bot", "Steve", "delhome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertEqual(recorder.commands, ["tpa Steve"])
        self.assertIsNotNone(self.store.slot_for("Bot", "家"))
        self.assertTrue(any("还在进行中" in text for text in recorder.replies))

    def test_delhome_non_master_ignored(self) -> None:
        self.store.assign("Bot", "家")
        recorder = Recorder()
        service = self.make_service()
        self.assertFalse(service.handle(
            "Bot", "Alex", "delhome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, [])
        self.assertIsNotNone(self.store.slot_for("Bot", "家"))

    def test_home_store_remove(self) -> None:
        self.assertEqual(self.store.assign("Bot", "家"), 1)
        self.assertEqual(self.store.assign("Bot", "矿洞"), 2)
        self.assertEqual(self.store.remove("BOT", "家"), 1)
        self.assertIsNone(self.store.slot_for("Bot", "家"))
        self.assertEqual(self.store.snapshot("Bot"), {"矿洞": 2})
        self.assertIsNone(self.store.remove("Bot", "家"))
        reopened = HomeStore(self.store.path)
        self.assertEqual(reopened.snapshot("Bot"), {"矿洞": 2})

    def test_format_home_list_limits_long_lists(self) -> None:
        homes = {f"家{i}": i for i in range(1, 12)}
        text = format_home_list(homes)
        self.assertIn("已保存 11 个传送点", text)
        self.assertIn("1. 家1", text)
        self.assertNotIn("9. 家9", text)
        self.assertIn("…等 11 个", text)


if __name__ == "__main__":
    unittest.main()
