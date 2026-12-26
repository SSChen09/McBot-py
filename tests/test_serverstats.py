"""服务器性能估算与 info 状态文案的测试。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from mcbot import serverstats


class ServerStatsTest(unittest.TestCase):
    def test_tps_from_world_age_delta(self):
        stats = serverstats.ServerStats()
        with mock.patch("mcbot.serverstats.time.monotonic", side_effect=[1.0, 2.0, 3.0]):
            stats.update_time(1000)
            self.assertIsNone(stats.snapshot()["tps"])
            stats.update_time(1020)
            self.assertEqual(stats.snapshot()["tps"], 20.0)
            stats.update_time(1030)  # 1 秒只走了 10 tick
            snap = stats.snapshot()
        self.assertLess(snap["tps"], 20.0)
        self.assertGreater(snap["tps"], 10.0)
        self.assertGreater(snap["mspt"], 50.0)

    def test_reset_clears_sample(self):
        stats = serverstats.ServerStats()
        with mock.patch("mcbot.serverstats.time.monotonic", side_effect=[1.0, 2.0]):
            stats.update_time(0)
            stats.update_time(20)
        self.assertIsNotNone(stats.snapshot()["tps"])
        stats.reset()
        self.assertIsNone(stats.snapshot()["tps"])


class FormatInfoTest(unittest.TestCase):
    def test_info_contains_metrics(self):
        client = SimpleNamespace(
            latency_ms=42,
            health=17.0,
            food=15.0,
            server_stats=SimpleNamespace(
                snapshot=lambda: {"tps": 19.8, "mspt": 50.5}),
        )
        with mock.patch("mcbot.serverstats.system_snapshot",
                        return_value={"cpu": 23.0, "mem_used": 6.2,
                                      "mem_total": 15.8}):
            text = serverstats.format_info(client)
        self.assertIn("42ms", text)
        self.assertIn("19.8", text)
        self.assertIn("17/20", text)
        self.assertIn("15/20", text)
        self.assertIn("23%", text)
        self.assertIn("6.2/15.8GB", text)

    def test_info_handles_missing_metrics(self):
        client = SimpleNamespace(
            latency_ms=None, health=20.0, food=20.0,
            server_stats=SimpleNamespace(
                snapshot=lambda: {"tps": None, "mspt": None}),
        )
        with mock.patch("mcbot.serverstats.system_snapshot",
                        return_value={"cpu": None, "mem_used": None,
                                      "mem_total": None}):
            text = serverstats.format_info(client)
        self.assertIn("—", text)


class SummarizePlayerPingsTest(unittest.TestCase):
    def test_summary_max_min_avg(self):
        summary = serverstats.summarize_player_pings([
            {"name": "Alice", "ping": 12},
            {"name": "Bob", "ping": 98},
            {"name": "Carol", "ping": 40},
        ])
        self.assertEqual(summary["count"], 3)
        self.assertEqual(summary["known"], 3)
        self.assertEqual(summary["max"], {"name": "Bob", "ping": 98})
        self.assertEqual(summary["min"], {"name": "Alice", "ping": 12})
        self.assertEqual(summary["avg"], 50.0)
        self.assertEqual([p["name"] for p in summary["players"]],
                         ["Alice", "Bob", "Carol"])

    def test_unknown_ping_ignored_in_stats(self):
        summary = serverstats.summarize_player_pings([
            {"name": "Alice", "ping": 20},
            {"name": "Bob", "ping": None},
            {"name": "Carol", "ping": "30"},
            {"name": "Dave", "ping": "oops"},
        ])
        self.assertEqual(summary["count"], 4)
        self.assertEqual(summary["known"], 2)
        self.assertEqual(summary["max"], {"name": "Carol", "ping": 30})
        self.assertEqual(summary["min"], {"name": "Alice", "ping": 20})
        self.assertEqual(summary["avg"], 25.0)
        self.assertEqual([p["ping"] for p in summary["players"]],
                         [20, None, 30, None])

    def test_empty_or_all_unknown(self):
        empty = serverstats.summarize_player_pings([])
        self.assertEqual(empty["players"], [])
        self.assertIsNone(empty["max"])
        self.assertIsNone(empty["min"])
        self.assertIsNone(empty["avg"])
        unknown = serverstats.summarize_player_pings([{"name": "A", "ping": None}])
        self.assertIsNone(unknown["max"])
        self.assertIsNone(unknown["min"])
        self.assertIsNone(unknown["avg"])
        self.assertEqual(unknown["count"], 1)


if __name__ == "__main__":
    unittest.main()
