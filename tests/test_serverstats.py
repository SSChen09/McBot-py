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


if __name__ == "__main__":
    unittest.main()
