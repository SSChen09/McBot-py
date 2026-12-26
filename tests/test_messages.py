"""文案表（mcbot/messages.py）的自检：键齐全、占位符可填充、引用一致。"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mcbot import chat_command, keycmd, messages, teleport

# 所有占位符的示例值，用来验证每条文案都能正常 format
SAMPLE = {
    "name": "家",
    "account": "LuoBot_Zako",
    "next": "LuoBot_Zako",
    "reason": "无效的家名称",
    "command": "list",
    "error": "未连接",
    "lines": "在线玩家：Alice",
    "perm": "abc123",
    "key": "xyz789",
    "minutes": 9,
    "seconds": 30,
    "time": "23:59",
    "count": 11,
    "items": "家、矿洞",
    "limit": 32,
    "x": 100.0,
    "y": 64.0,
    "z": 200.0,
    "radius": 64.0,
    "distance": 12.0,
    "latency": "42ms",
    "ping": "42ms",
    "tps": "19.8",
    "mspt": "51",
    "health": "20",
    "food": "18",
    "cpu": "23",
    "mem_used": "6.2",
    "mem_total": "15.8",
}

_REF_RE = re.compile(r'messages\.text\(\s*"([^"]+)"')
_PKG = Path(__file__).resolve().parent.parent / "mcbot"


def _referenced_keys() -> set[str]:
    keys: set[str] = set()
    for path in _PKG.glob("*.py"):
        keys.update(_REF_RE.findall(path.read_text(encoding="utf-8")))
    return keys


class MessagesTest(unittest.TestCase):
    def test_all_texts_are_non_empty(self):
        self.assertTrue(messages.TEXTS)
        for key, value in messages.TEXTS.items():
            self.assertTrue(value.strip(), f"{key} 是空文案")
            self.assertNotIn("\n", value, f"{key} 含有换行")

    def test_all_placeholders_have_sample_values(self):
        for key, value in messages.TEXTS.items():
            filled = messages.text(key, **SAMPLE)
            self.assertNotIn("{", filled, f"{key} 的占位符没有示例值：{value}")
            self.assertNotIn("}", filled, f"{key} 的占位符没有示例值：{value}")

    def test_referenced_keys_exist(self):
        referenced = _referenced_keys()
        self.assertIn("teleport.usage", referenced)
        missing = sorted(referenced - set(messages.TEXTS))
        self.assertEqual(missing, [], f"代码引用了不存在的文案键：{missing}")

    def test_unknown_key_is_visible(self):
        self.assertEqual(messages.text("nope.missing"), "[文案缺失：nope.missing]")

    def test_bad_placeholder_does_not_raise(self):
        self.assertIsInstance(messages.text("command.done", command="list"), str)

    def test_usages_come_from_table(self):
        self.assertEqual(chat_command.USAGE, messages.text("command.usage"))
        # 三个模块的文案引用都能正常填充
        self.assertIn("家", teleport.format_home_list(["家"]))
        self.assertTrue(keycmd.is_master("Owner", ["owner"]))


class MessagesOverrideTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "messages.json"
        self.patch = mock.patch.object(messages, "OVERRIDE_FILE", self.path)
        self.patch.start()
        messages.reload()

    def tearDown(self):
        self.patch.stop()
        messages.reload()
        self.tmp.cleanup()

    def test_validate_rejects_unknown_key(self):
        with self.assertRaises(ValueError):
            messages.save({"texts": {"teleport.nope": "喵"}})

    def test_validate_rejects_empty_and_multiline(self):
        with self.assertRaises(ValueError):
            messages.save({"texts": {"teleport.busy": "  "}})
        with self.assertRaises(ValueError):
            messages.save({"texts": {"teleport.busy": "第一行\n第二行"}})

    def test_save_applies_partial_override(self):
        warnings = messages.save({"version": 1, "texts": {
            "teleport.busy": "自定义忙喵",
            "command.usage": "改过的用法",
        }})
        self.assertTrue(warnings)  # 其余键回退默认，应有提示
        self.assertTrue(self.path.is_file())
        self.assertEqual(messages.text("teleport.busy"), "自定义忙喵")
        self.assertEqual(messages.text("command.usage"), "改过的用法")
        self.assertEqual(messages.text("keycmd.none"), messages.TEXTS["keycmd.none"])
        self.assertTrue(messages.has_override())
        import json as _json
        raw = _json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(raw["version"], 1)
        self.assertEqual(raw["texts"]["teleport.busy"], "自定义忙喵")

    def test_reload_picks_up_hand_edited_file(self):
        self.path.write_text(json.dumps(
            {"texts": {"command.done": "收到：{lines}"}}, ensure_ascii=False),
            encoding="utf-8")
        self.assertEqual(messages.reload(), "")
        self.assertEqual(messages.text("command.done", lines="ok"), "收到：ok")
        self.assertEqual(messages.text("teleport.busy"), messages.TEXTS["teleport.busy"])

    def test_broken_json_falls_back_to_defaults(self):
        self.path.write_text("{ 不是 JSON", encoding="utf-8")
        error = messages.reload()
        self.assertTrue(error)
        self.assertEqual(messages.text("teleport.busy"), messages.TEXTS["teleport.busy"])

    def test_reset_restores_defaults(self):
        messages.save({"texts": {"teleport.busy": "临时"}})
        self.assertTrue(messages.reset())
        self.assertFalse(messages.has_override())
        self.assertEqual(messages.text("teleport.busy"), messages.TEXTS["teleport.busy"])
        self.assertFalse(messages.reset())


if __name__ == "__main__":
    unittest.main()
