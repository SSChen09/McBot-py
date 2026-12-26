"""多账号传送点路由 / 唤醒 / 归属表测试（不连接服务器）。"""
from __future__ import annotations

import sys
import os
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcbot.home_table import HomeTable  # noqa: E402
from mcbot.teleport import TeleportService  # noqa: E402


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


def _make_tmp_file() -> Path:
    base = Path(os.environ.get("TEMP") or os.environ.get("TMP") or ".")
    return base / f"teleport_table_{os.getpid()}_{time.time_ns()}.json"


def _cleanup(path: Path) -> None:
    for p in (path, path.with_name(path.name + ".tmp")):
        try:
            p.unlink()
        except OSError:
            pass


class HomeTableTest(unittest.TestCase):
    def test_persistence_and_queries(self) -> None:
        path = _make_tmp_file()
        try:
            table = HomeTable(path)
            table.add("main", "家")
            table.set_homes("sub", ["农场", "矿洞"])
            table.set_full("main", True)
            table.save()

            again = HomeTable(path)
            self.assertEqual(again.homes_of("MAIN"), ["家"])
            self.assertEqual(again.homes_of("sub"), ["农场", "矿洞"])
            self.assertTrue(again.is_full("Main"))
            self.assertEqual(again.owners_of("矿洞"), ["sub"])
            self.assertEqual(again.owners_of("不存在"), [])

            again.remove("sub", "农场")
            self.assertEqual(again.homes_of("sub"), ["矿洞"])
            self.assertFalse(again.is_full("sub"))
            again.add("sub", "农场")
            self.assertEqual(again.homes_of("sub"), ["矿洞", "农场"])
            again.remove("sub")
            self.assertEqual(again.homes_of("sub"), [])
        finally:
            _cleanup(path)


class TeleportRoutingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.table_path = _make_tmp_file()
        self.services = []

    def tearDown(self) -> None:
        for service in self.services:
            service.shutdown()
        _cleanup(self.table_path)

    def make_service(self, table: HomeTable | None = None, **kwargs):
        defaults = dict(
            timeout_tpa=0.5, timeout_home=0.5, timeout_accept=0.5,
            timeout_saving=0.05, timeout_list=0.1, list_quiet=0.02,
            timeout_wake=0.5, wake_poll=0.01, wake_settle=0.01,
            return_delay=0.05, cooldown=0.0,
            guard_delay=0.02, guard_cooldown=0.0, guard_resume_delay=0.02,
            table_path=self.table_path, main_account="main",
            home_limit=1, accounts=["main", "sub"])
        defaults.update(kwargs)
        service = TeleportService(**defaults)
        if table is not None:
            service.table = table
        self.services.append(service)
        return service

    def wait_until(self, predicate, timeout: float = 2.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.01)
        return predicate()

    def test_sethome_goes_to_sub_when_main_full(self) -> None:
        table = HomeTable(self.table_path)
        table.set_homes("main", ["旧家"])
        sent = []

        def send_to(account: str, command: str) -> None:
            sent.append((account, command))

        service = self.make_service(
            table=table, is_online=lambda name: True, send_to=send_to)
        main, sub = Recorder(), Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "sethome 新家", ["Steve"],
            main.send, main.reply, main.log))
        self.assertEqual(main.commands, [])
        self.assertEqual(sent, [("sub", "tpa Steve")])
        self.assertEqual(service.table.homes_of("main"), ["旧家"])

        service.on_teleport("sub", 1.0, 2.0, 3.0)
        self.assertEqual(sent, [("sub", "tpa Steve"), ("sub", "sethome 新家")])
        service.on_chat("sub", "已设置你的家为 新家")
        self.assertTrue(self.wait_until(
            lambda: ("sub", "home home") in sent))
        self.assertIn("新家", service.table.homes_of("sub"))
        # 保存到运行目录
        self.assertTrue(self.table_path.exists())

    def test_goto_routes_to_online_sub(self) -> None:
        table = HomeTable(self.table_path)
        table.set_homes("sub", ["矿洞"])
        sent = []
        service = self.make_service(
            table=table, is_online=lambda name: True,
            send_to=lambda a, c: sent.append((a, c)))
        main = Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "goto 矿洞", ["Steve"],
            main.send, main.reply, main.log))
        self.assertEqual(main.commands, [])
        self.assertEqual(sent, [("sub", "home 矿洞")])

        service.on_teleport("sub", 4.0, 5.0, 6.0)
        self.assertEqual(sent[-1], ("sub", "tpahere Steve"))
        service.on_chat("sub", "Steve 已接受你的传送请求。")
        self.assertTrue(self.wait_until(
            lambda: ("sub", "home home") in sent))

    def test_goto_missing_on_main_probes_subs_even_without_table(self) -> None:
        """归属表为空/落后时，主账号被服务器告知没有该家后应探测子账号。"""
        sent = []
        service = self.make_service(
            is_online=lambda name: True,
            send_to=lambda a, c: sent.append((a, c)))
        main = Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "goto 矿洞", ["Steve"],
            main.send, main.reply, main.log))
        self.assertEqual(main.commands, ["home 矿洞"])
        service.on_chat("main", "错误：家「矿洞」不存在！")
        self.assertEqual(sent, [("sub", "home 矿洞")])

    def test_offline_sub_is_woken_then_routed(self) -> None:
        table = HomeTable(self.table_path)
        table.set_homes("sub", ["矿洞"])
        online = {"sub": False}
        woke = []
        sent = []

        def wake(account: str) -> None:
            woke.append(account)
            online[account] = True

        service = self.make_service(
            table=table, is_online=lambda name: online.get(name, False),
            wake=wake, send_to=lambda a, c: sent.append((a, c)))
        main = Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "goto 矿洞", ["Steve"],
            main.send, main.reply, main.log))
        self.assertEqual(woke, ["sub"])
        self.assertEqual(sent, [])
        self.assertTrue(self.wait_until(
            lambda: ("sub", "home 矿洞") in sent))

    def test_server_full_on_saving_retries_sub(self) -> None:
        sent = []
        service = self.make_service(
            is_online=lambda name: True,
            send_to=lambda a, c: sent.append((a, c)))
        main = Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "sethome 新家", ["Steve"],
            main.send, main.reply, main.log))
        self.assertEqual(main.commands, ["tpa Steve"])
        service.on_teleport("main", 1.0, 2.0, 3.0)
        self.assertEqual(main.commands, ["tpa Steve", "sethome 新家"])
        service.on_chat("main", "你已达到家数量上限")
        self.assertTrue(service.table.is_full("main"))
        self.assertEqual(sent, [("sub", "tpa Steve")])

    def test_listhome_updates_table(self) -> None:
        service = self.make_service(is_online=lambda name: True)
        rec = Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "listhome", ["Steve"],
            rec.send, rec.reply, rec.log))
        service.on_chat("main", "你的家：矿洞, 农场")
        self.assertTrue(self.wait_until(
            lambda: service.table.homes_of("main") == ["矿洞", "农场"]))

    def test_delhome_routed_to_owner(self) -> None:
        table = HomeTable(self.table_path)
        table.set_homes("sub", ["矿洞"])
        sent = []
        service = self.make_service(
            table=table, is_online=lambda name: True,
            send_to=lambda a, c: sent.append((a, c)))
        main = Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "delhome 矿洞", ["Steve"],
            main.send, main.reply, main.log))
        self.assertEqual(sent, [("sub", "delhome 矿洞")])
        self.assertEqual(service.table.homes_of("sub"), [])

    def test_woken_sub_auto_offline_after_goto(self) -> None:
        table = HomeTable(self.table_path)
        table.set_homes("sub", ["矿洞"])
        online = {"sub": False}
        woke = []
        sent = []
        offlined = []

        def wake(account: str) -> None:
            woke.append(account)
            online[account] = True

        def offline(account: str) -> None:
            offlined.append(account)
            online[account] = False

        service = self.make_service(
            table=table, is_online=lambda name: online.get(name, False),
            wake=wake, offline=offline, offline_delay=0.02,
            send_to=lambda a, c: sent.append((a, c)))
        main = Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "goto 矿洞", ["Steve"],
            main.send, main.reply, main.log))
        self.assertEqual(woke, ["sub"])
        self.assertTrue(self.wait_until(
            lambda: ("sub", "home 矿洞") in sent))
        service.on_teleport("sub", 4.0, 5.0, 6.0)
        service.on_chat("sub", "Steve 已接受你的传送请求。")
        self.assertTrue(self.wait_until(
            lambda: ("sub", "home home") in sent))
        self.assertTrue(self.wait_until(lambda: offlined == ["sub"]))
        self.assertFalse(online["sub"])

    def test_woken_sub_auto_offline_after_sethome(self) -> None:
        table = HomeTable(self.table_path)
        table.set_homes("main", ["旧家"])
        online = {"sub": False}
        sent = []
        offlined = []

        def wake(account: str) -> None:
            online[account] = True

        service = self.make_service(
            table=table, is_online=lambda name: online.get(name, False),
            wake=wake,
            offline=lambda account: (offlined.append(account),
                                     online.__setitem__(account, False)),
            offline_delay=0.02,
            send_to=lambda a, c: sent.append((a, c)))
        main = Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "sethome 新家", ["Steve"],
            main.send, main.reply, main.log))
        self.assertTrue(self.wait_until(
            lambda: ("sub", "tpa Steve") in sent))
        service.on_teleport("sub", 1.0, 2.0, 3.0)
        self.assertEqual(sent[-1], ("sub", "sethome 新家"))
        service.on_chat("sub", "已设置你的家为 新家")
        self.assertTrue(self.wait_until(
            lambda: ("sub", "home home") in sent))
        self.assertTrue(self.wait_until(lambda: offlined == ["sub"]))
        self.assertIn("新家", service.table.homes_of("sub"))

    def test_already_online_sub_is_not_offlined(self) -> None:
        table = HomeTable(self.table_path)
        table.set_homes("sub", ["矿洞"])
        sent = []
        offlined = []
        service = self.make_service(
            table=table, is_online=lambda name: True,
            offline=offlined.append, offline_delay=0.02,
            send_to=lambda a, c: sent.append((a, c)))
        main = Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "goto 矿洞", ["Steve"],
            main.send, main.reply, main.log))
        service.on_teleport("sub", 4.0, 5.0, 6.0)
        service.on_chat("sub", "Steve 已接受你的传送请求。")
        self.assertTrue(self.wait_until(
            lambda: ("sub", "home home") in sent))
        time.sleep(0.1)
        self.assertEqual(offlined, [])

    def test_guard_prevents_auto_offline(self) -> None:
        table = HomeTable(self.table_path)
        table.set_homes("sub", ["矿洞"])
        online = {"sub": False}
        sent = []
        offlined = []

        def wake(account: str) -> None:
            online[account] = True

        service = self.make_service(
            table=table, is_online=lambda name: online.get(name, False),
            wake=wake, offline=offlined.append, offline_delay=0.02,
            send_to=lambda a, c: sent.append((a, c)))
        main = Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "guard 矿洞", ["Steve"],
            main.send, main.reply, main.log))
        self.assertTrue(self.wait_until(
            lambda: ("sub", "home 矿洞") in sent))
        service.on_teleport("sub", 4.0, 5.0, 6.0)
        time.sleep(0.1)
        self.assertEqual(offlined, [])
        self.assertTrue(online["sub"])

    def test_auto_offline_can_be_disabled(self) -> None:
        table = HomeTable(self.table_path)
        table.set_homes("sub", ["矿洞"])
        online = {"sub": False}
        sent = []
        offlined = []

        def wake(account: str) -> None:
            online[account] = True

        service = self.make_service(
            table=table, is_online=lambda name: online.get(name, False),
            wake=wake, offline=offlined.append, offline_delay=0.02,
            auto_offline=False,
            send_to=lambda a, c: sent.append((a, c)))
        main = Recorder()
        self.assertTrue(service.handle(
            "main", "Steve", "goto 矿洞", ["Steve"],
            main.send, main.reply, main.log))
        self.assertTrue(self.wait_until(
            lambda: ("sub", "home 矿洞") in sent))
        service.on_teleport("sub", 4.0, 5.0, 6.0)
        service.on_chat("sub", "Steve 已接受你的传送请求。")
        self.assertTrue(self.wait_until(
            lambda: ("sub", "home home") in sent))
        time.sleep(0.1)
        self.assertEqual(offlined, [])


if __name__ == "__main__":
    unittest.main()
