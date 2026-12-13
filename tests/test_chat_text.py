"""chat_text 文本合并/分段测试。"""
import unittest

from mcbot import chat_text


class ChatTextTests(unittest.TestCase):
    def test_normalize_removes_newlines_and_extra_spaces(self):
        self.assertEqual(chat_text.normalize("第一行\n\n第二行  "), "第一行；第二行")

    def test_merge_joins_short_lines(self):
        self.assertEqual(chat_text.merge(["甲", "", "乙"]), "甲；乙")

    def test_pack_keeps_short_text_in_one_chunk(self):
        self.assertEqual(chat_text.pack("你好呀"), ["你好呀"])

    def test_pack_splits_long_text_on_punctuation(self):
        text = "第一句话。" * 80
        chunks = chat_text.pack(text, limit=60)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 60 for chunk in chunks))
        self.assertTrue(all(chunk.endswith("。") for chunk in chunks))

    def test_private_commands_fits_tell_limit(self):
        sender = "TheSu_KY"
        text = "甲" * 500
        commands = chat_text.private_commands(sender, text)
        self.assertGreater(len(commands), 1)
        for command in commands:
            self.assertLessEqual(len(command), 240)
            self.assertTrue(command.startswith(f"tell {sender} "))
            self.assertIn("(", command)


if __name__ == "__main__":
    unittest.main()
