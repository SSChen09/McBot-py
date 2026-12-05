"""线路解析与自动切换的单元测试。"""

import threading
import unittest

from mcbot.routes import (
    MAX_LINE_FAILURES, describe_failure, line_address, next_line, parse_addr)


class ParseAddrTest(unittest.TestCase):
    def test_host_only(self):
        self.assertEqual(parse_addr("mc.example.com"), ("mc.example.com", 25565))

    def test_host_port(self):
        self.assertEqual(parse_addr("1.2.3.4:25566"), ("1.2.3.4", 25566))

    def test_bad_port_falls_back(self):
        self.assertEqual(parse_addr("host:abc"), ("host", 25565))

    def test_blank(self):
        self.assertEqual(parse_addr("  "), ("", 25565))


class LineAddressTest(unittest.TestCase):
    def test_str_keys(self):
        lines = {"1": " a:1 ", "2": "", "3": "c:3"}
        self.assertEqual(line_address(lines, 1), "a:1")
        self.assertEqual(line_address(lines, 2), "")
        self.assertEqual(line_address(lines, 4), "")

    def test_int_keys(self):
        self.assertEqual(line_address({3: "x:9"}, 3), "x:9")


class NextLineTest(unittest.TestCase):
    def test_skips_empty_and_wraps(self):
        lines = {"1": "a", "2": "", "3": "c", "4": ""}
        self.assertEqual(next_line(1, lines), 3)
        self.assertEqual(next_line(3, lines), 1)

    def test_none_when_no_other_line(self):
        self.assertIsNone(next_line(1, {"1": "a"}))

    def test_invalid_current_starts_from_one(self):
        self.assertEqual(next_line(0, {"1": "a", "4": "d"}), 4)
        self.assertEqual(next_line("x", {"1": "a", "2": "b"}), 2)

    def test_threshold_constant(self):
        self.assertEqual(MAX_LINE_FAILURES, 5)
        self.assertIn("6", describe_failure(6))
        self.assertIn("5", describe_failure(6))


class WebSwitchLineTest(unittest.TestCase):
    """复用 BotManager 的切换逻辑（不启动网络/界面）。"""

    def _manager(self, lines, current=1):
        from mcbot.webui import BotAccount, BotManager

        manager = BotManager.__new__(BotManager)
        manager._lock = threading.RLock()
        manager.config = {"current_line": current, "lines": lines}
        account = BotAccount(name="Bot")
        manager._by_name = {"Bot": account}
        manager._accounts = [account]
        return manager, account

    def test_switches_to_next_saved_line(self):
        manager, account = self._manager({"1": "a:1", "2": "", "3": "c:3"})
        self.assertEqual(manager._switch_line_locked(account), 3)
        self.assertEqual(account.line_no, 3)
        self.assertEqual(manager.config["current_line"], 3)

    def test_returns_none_without_other_line(self):
        manager, account = self._manager({"1": "a:1", "2": ""})
        self.assertIsNone(manager._switch_line_locked(account))
        self.assertEqual(account.line_no, 0)
        self.assertEqual(manager.config["current_line"], 1)

    def test_keeps_other_active_line(self):
        manager, account = self._manager({"1": "a:1", "2": "b:2"}, current=2)
        account.line_no = 1
        self.assertEqual(manager._switch_line_locked(account), 2)
        self.assertEqual(manager.config["current_line"], 2)

    def test_line_address_falls_back_to_main_addr(self):
        manager, _ = self._manager({"1": "", "2": ""})
        manager.config["addr"] = "main:25565"
        self.assertEqual(manager._line_addr(1), "main:25565")


if __name__ == "__main__":
    unittest.main()
