"""私聊 sethome / goto / delhome / listhome / guard 流程测试（不连接服务器）。"""
from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcbot.teleport import (  # noqa: E402
    TeleportService,
    format_home_list,
    parse_command,
    parse_home_names,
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
        self.services = []

    def tearDown(self) -> None:
        for service in self.services:
            service.shutdown()

    def make_service(self, **kwargs) -> TeleportService:
        defaults = dict(
            timeout_tpa=2.0, timeout_home=2.0, timeout_accept=2.0,
            timeout_saving=0.05, timeout_list=0.3, list_quiet=0.05,
            return_delay=0.05, cooldown=0.0,
            guard_delay=0.02, guard_cooldown=0.0, guard_resume_delay=0.02)
        defaults.update(kwargs)
        service = TeleportService(**defaults)
        self.services.append(service)
        return service

    def wait_until(self, predicate, timeout: float = 2.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.01)
        return predicate()

    # ---- sethome / goto ----

    def test_sethome_then_goto_round_trip(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "sethome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, ["tpa Steve"])
        self.assertFalse(any("序号" in text for text in recorder.replies))

        service.on_teleport("Bot", 10.0, 64.0, 10.0)
        self.assertEqual(recorder.commands, ["tpa Steve", "sethome 家"])
        self.assertTrue(self.wait_until(
            lambda: "home home" in recorder.commands))
        self.assertTrue(any("已保存" in text for text in recorder.replies))

        # 不再读取本地文件：goto 直接向服务器发送 /home <名称>。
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

    def test_goto_unknown_name_asks_server(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "goto 不存在", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, ["home 不存在"])
        service.on_chat("Bot", "错误：家「不存在」不存在！")
        self.assertTrue(any("服务器上没有名为" in text for text in recorder.replies))
        self.assertTrue(self.wait_until(
            lambda: "home home" in recorder.commands))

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
        recorder = Recorder()
        service = self.make_service(timeout_accept=5.0)
        service.handle(
            "Bot", "Steve", "goto 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_teleport("Bot", 1.0, 2.0, 3.0)
        service.on_chat("Bot", "Alex 接受了 Bob 的传送请求。")
        self.assertNotIn("home home", recorder.commands)

    def test_deny_returns_home(self) -> None:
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
        recorder = Recorder()
        service = self.make_service(timeout_home=5.0)
        service.handle(
            "Bot", "Steve", "goto 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_chat("Bot", "错误：家「家」不存在！")
        self.assertTrue(any("服务器上没有名为" in text for text in recorder.replies))
        self.assertTrue(self.wait_until(
            lambda: "home home" in recorder.commands))

    def test_goto_missing_home_detected_from_server_home_list(self) -> None:
        # 实际服务器在 /home <不存在的名称> 时返回家列表，而不是“不存在”字样。
        recorder = Recorder()
        service = self.make_service(timeout_home=5.0)
        service.handle(
            "Bot", "Steve", "goto jkl", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_chat("Bot", "家：home, du, dongbu, lao")
        self.assertTrue(any("服务器上没有名为" in text for text in recorder.replies))
        self.assertTrue(self.wait_until(
            lambda: "home home" in recorder.commands))

    def test_goto_existing_home_list_does_not_report_missing(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_home=5.0)
        service.handle(
            "Bot", "Steve", "goto du", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_chat("Bot", "家：home, du, dongbu, lao")
        service.on_chat("Bot", "传送到du。")
        self.assertFalse(any("服务器上没有名为" in text for text in recorder.replies))

    def test_goto_teleport_success_line_is_not_home_list(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_home=5.0)
        service.handle(
            "Bot", "Steve", "goto 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_chat("Bot", "传送到home。")
        self.assertFalse(any("服务器上没有名为" in text for text in recorder.replies))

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

    # ---- listhome ----

    def test_parse_delhome_and_listhome(self) -> None:
        self.assertEqual(parse_command("delhome 家"), ("delhome", "家"))
        self.assertEqual(parse_command("/DELHOME  矿 洞 "), ("delhome", "矿 洞"))
        self.assertEqual(parse_command("listhome"), ("listhome", ""))
        self.assertEqual(parse_command("/listhome"), ("listhome", ""))
        self.assertEqual(parse_command("delhome"), ("delhome", ""))
        self.assertIsNone(parse_command("listhomes"))

    def test_listhome_sends_home_and_parses_server_list(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "listhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, ["home"])
        service.on_chat("Bot", "你的家：矿洞，家，农场")
        self.assertTrue(self.wait_until(lambda: bool(recorder.replies)))
        text = recorder.replies[0]
        self.assertIn("3 个家", text)
        self.assertIn("矿洞、家、农场", text)
        # 不显示序号
        self.assertNotIn("1.", text)
        self.assertNotIn("序号", text)

    def test_listhome_parses_numbered_multiline_list(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        service.handle(
            "Bot", "Steve", "listhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_chat("Bot", "你的家列表：")
        service.on_chat("Bot", "1. 家")
        service.on_chat("Bot", "2. 矿洞")
        service.on_chat("Bot", "3. 农场")
        self.assertTrue(self.wait_until(lambda: bool(recorder.replies)))
        text = recorder.replies[0]
        self.assertIn("3 个家", text)
        self.assertIn("家、矿洞、农场", text)
        self.assertNotIn("1. ", text)

    def test_listhome_empty_server_list(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        service.handle(
            "Bot", "Steve", "listhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_chat("Bot", "你还没有家，先用 /sethome 设置一个吧。")
        self.assertTrue(self.wait_until(lambda: bool(recorder.replies)))
        self.assertIn("还没有家", recorder.replies[0])

    def test_listhome_timeout_without_server_reply(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_list=0.05)
        service.handle(
            "Bot", "Steve", "listhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertTrue(self.wait_until(lambda: bool(recorder.replies)))
        self.assertIn("没等到家列表", recorder.replies[0])

    def test_listhome_raw_fallback_when_unparsable(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        service.handle(
            "Bot", "Steve", "listhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_chat("Bot", "Homes")
        self.assertTrue(self.wait_until(lambda: bool(recorder.replies)))
        self.assertIn("服务器说：Homes", recorder.replies[0])

    def test_listhome_ignores_public_chat(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_list=0.1)
        service.handle(
            "Bot", "Steve", "listhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.on_chat("Bot", "<Steve> 你家在哪")
        service.on_chat("Bot", "Steve » 你家在哪")
        self.assertTrue(self.wait_until(lambda: bool(recorder.replies)))
        self.assertIn("没等到家列表", recorder.replies[0])

    def test_listhome_blocked_while_job_active(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_tpa=5.0)
        service.handle(
            "Bot", "Steve", "sethome 矿洞", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.handle(
            "Bot", "Steve", "listhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertEqual(recorder.commands, ["tpa Steve"])
        self.assertTrue(any("还在进行中" in text for text in recorder.replies))

    # ---- delhome ----

    def test_delhome_sends_server_command(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "delhome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, ["delhome 家"])
        text = recorder.replies[-1]
        self.assertIn("已经让服务器删除传送点「家」", text)
        self.assertIn("listhome", text)
        self.assertNotIn("序号", text)

    def test_delhome_without_name_shows_usage(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        service.handle(
            "Bot", "Steve", "delhome", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertEqual(recorder.commands, [])
        self.assertTrue(any("用法" in text for text in recorder.replies))

    def test_delhome_send_failure_reports(self) -> None:
        class FailingRecorder(Recorder):
            def send(self, command: str) -> None:
                raise ConnectionError("未连接")

        recorder = FailingRecorder()
        service = self.make_service()
        service.handle(
            "Bot", "Steve", "delhome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertTrue(any("失败" in text for text in recorder.replies))
        self.assertTrue(any("未连接" in text for text in recorder.logs))

    def test_delhome_blocked_while_job_active(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_tpa=5.0)
        service.handle(
            "Bot", "Steve", "sethome 矿洞", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        service.handle(
            "Bot", "Steve", "delhome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log)
        self.assertEqual(recorder.commands, ["tpa Steve"])
        self.assertTrue(any("还在进行中" in text for text in recorder.replies))

    def test_delhome_non_master_ignored(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertFalse(service.handle(
            "Bot", "Alex", "delhome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, [])


    # ---- 定点守护 ----

    def test_guard_goes_to_home_then_returns_when_far(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, ["home 家"])
        self.assertTrue(any("先去传送点" in text for text in recorder.replies))

        service.on_teleport("Bot", 10.0, 64.0, 10.0)
        self.assertTrue(any("已在传送点" in text for text in recorder.replies))
        self.assertEqual(recorder.commands, ["home 家"])

        service.on_teleport("Bot", 100.0, 64.0, 100.0)
        self.assertTrue(self.wait_until(
            lambda: recorder.commands.count("home 家") == 2))
        self.assertTrue(any("准备自动返回" in text for text in recorder.logs))

        service.on_teleport("Bot", 12.0, 64.0, 10.0)
        self.assertTrue(any("已回到传送点" in text for text in recorder.logs))

    def test_guard_explicit_coords_returns_when_far(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        service.on_teleport("Bot", 0.0, 64.0, 0.0)
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 100 64 100 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, [])
        self.assertTrue(any("守护点" in text for text in recorder.replies))
        self.assertTrue(self.wait_until(
            lambda: "home 家" in recorder.commands))

    def test_guard_within_radius_does_not_return(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        service.on_teleport("Bot", 30.0, 64.0, 30.0)
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 0 64 0 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        time.sleep(0.15)
        self.assertEqual(recorder.commands, [])

    def test_guard_radius_boundary_is_exact(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        service.on_teleport("Bot", 64.0, 64.0, 0.0)
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 0 64 0 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        time.sleep(0.1)
        self.assertEqual(recorder.commands, [], "正好 64 格不应触发返回")

        service.on_teleport("Bot", 64.1, 64.0, 0.0)
        self.assertTrue(self.wait_until(
            lambda: "home 家" in recorder.commands))

    def test_guard_status_and_duplicate(self) -> None:
        recorder = Recorder()
        service = self.make_service(guard_delay=0.3)
        service.on_teleport("Bot", 100.0, 64.0, 100.0)
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 0 64 0 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertTrue(any("现在距离" in text for text in recorder.replies))
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 别的", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertTrue(any("已经在守护" in text for text in recorder.replies))

    def test_guard_status_when_none(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertTrue(any("没有在定点守护" in text for text in recorder.replies))

    def test_guard_bad_coords_and_usage(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 100 64 200", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertTrue(any("guard 用法" in text for text in recorder.replies))
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard a b c 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertTrue(any("坐标要写成数字" in text for text in recorder.replies))

    def test_guard_blocked_while_job_active(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "sethome 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, ["tpa Steve"])
        self.assertTrue(any("还在进行中" in text for text in recorder.replies))

    def test_guard_server_missing(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 不存在", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        service.on_chat("Bot", "错误：家「不存在」不存在！")
        self.assertTrue(any("服务器上没有名为" in text for text in recorder.replies))
        time.sleep(0.1)
        self.assertNotIn("home home", recorder.commands)

    def test_guard_missing_home_detected_from_server_home_list(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_home=5.0)
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard jkl", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        service.on_chat("Bot", "家：home, du, dongbu, lao")
        self.assertTrue(any("服务器上没有名为" in text for text in recorder.replies))
        time.sleep(0.1)
        self.assertNotIn("home home", recorder.commands)

    def test_guard_timeout_returns_home(self) -> None:
        recorder = Recorder()
        service = self.make_service(timeout_home=0.05)
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertTrue(self.wait_until(
            lambda: "home home" in recorder.commands))
        self.assertTrue(any("没到达传送点" in text for text in recorder.replies))

    def test_unguard_cancels_pending_and_stops_auto_return(self) -> None:
        recorder = Recorder()
        service = self.make_service(guard_delay=0.3)
        service.on_teleport("Bot", 0.0, 64.0, 0.0)
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 1000 64 1000 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertTrue(service.handle(
            "Bot", "Steve", "unguard", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertTrue(any("取消定点守护" in text for text in recorder.replies))
        time.sleep(0.4)
        self.assertEqual(recorder.commands, [])

        pending = Recorder()
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 家", ["Steve"],
            pending.send, pending.reply, pending.log))
        self.assertTrue(service.handle(
            "Bot", "Steve", "unguard", ["Steve"],
            pending.send, pending.reply, pending.log))
        self.assertEqual(pending.commands, ["home 家"])
        self.assertTrue(any("取消" in text for text in pending.replies))

    def test_guard_survives_disconnect(self) -> None:
        recorder = Recorder()
        service = self.make_service(guard_delay=0.05)
        service.on_teleport("Bot", 0.0, 64.0, 0.0)
        self.assertTrue(service.handle(
            "Bot", "Steve", "guard 0 64 0 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        service.cancel("Bot", "连接断开")
        # 重连后位置同步到远处，守护仍然生效。
        service.on_teleport("Bot", 300.0, 64.0, 300.0)
        self.assertTrue(self.wait_until(
            lambda: "home 家" in recorder.commands))

    def test_guard_non_master_ignored(self) -> None:
        recorder = Recorder()
        service = self.make_service()
        self.assertFalse(service.handle(
            "Bot", "Alex", "guard 家", ["Steve"],
            recorder.send, recorder.reply, recorder.log))
        self.assertEqual(recorder.commands, [])
        self.assertEqual(recorder.replies, [])


class ParseHomeNamesTest(unittest.TestCase):
    def test_common_formats(self) -> None:
        self.assertEqual(
            parse_home_names(["你的家：家，矿洞"]), ["家", "矿洞"])
        self.assertEqual(
            parse_home_names(["Homes: home, mine"]), ["home", "mine"])
        self.assertEqual(
            parse_home_names(["1. home 2. test"]), ["home", "test"])
        self.assertEqual(
            parse_home_names(["[家, 矿洞]"]), ["家", "矿洞"])
        self.assertEqual(
            parse_home_names(["你的家: home、mine; 农场"]),
            ["home", "mine", "农场"])

    def test_deduplicates_and_skips_noise(self) -> None:
        self.assertEqual(
            parse_home_names(["家 家", "共 2 个", "传送点列表"]), ["家"])
        self.assertEqual(parse_home_names(["你还没有家"]), [])

    def test_format_home_list_has_no_numbers(self) -> None:
        text = format_home_list(["矿洞", "家", "农场"])
        self.assertIn("3 个家", text)
        self.assertIn("矿洞、家、农场", text)
        self.assertNotIn("1.", text)
        self.assertNotIn("2.", text)

    def test_format_home_list_limits_long_lists(self) -> None:
        names = [f"家{i}" for i in range(1, 12)]
        text = format_home_list(names)
        self.assertIn("11 个家", text)
        self.assertIn("家1", text)
        self.assertNotIn("家9", text)
        self.assertIn("…等 11 个", text)


if __name__ == "__main__":
    unittest.main()
