import unittest

from mcbot.chatmerge import ChatMerger, format_chat_line


class _Scheduler:
    def __init__(self):
        self.tasks = []

    def __call__(self, delay, fn):
        self.tasks.append(fn)

    def run_all(self):
        tasks, self.tasks = self.tasks, []
        for fn in tasks:
            fn()


class FormatChatLineTest(unittest.TestCase):
    def test_single_account_when_only_one_online(self):
        self.assertEqual(format_chat_line("hello", ["A"], 1), "hello")

    def test_single_account_when_multiple_online(self):
        self.assertEqual(format_chat_line("hello", ["A"], 2), "[A] hello")

    def test_merged_accounts(self):
        self.assertEqual(
            format_chat_line("hello", ["A", "B"], 2), "[A, B] hello")

    def test_empty_accounts(self):
        self.assertEqual(format_chat_line("hello", [], 2), "hello")


class ChatMergerTest(unittest.TestCase):
    def setUp(self):
        self.flushed = []
        self.scheduler = _Scheduler()
        self.merger = ChatMerger(
            on_flush=lambda text, accounts: self.flushed.append(
                (text, list(accounts))),
            schedule=self.scheduler)

    def test_merges_same_text_from_different_accounts(self):
        self.merger.add("hello", "A")
        self.merger.add("hello", "B")
        self.assertEqual(self.flushed, [])
        self.scheduler.run_all()
        self.assertEqual(self.flushed, [("hello", ["A", "B"])])

    def test_different_texts_stay_separate(self):
        self.merger.add("hello", "A")
        self.merger.add("world", "B")
        self.scheduler.run_all()
        self.assertEqual(
            sorted(self.flushed), [("hello", ["A"]), ("world", ["B"])])

    def test_same_account_repeat_flushes_previous(self):
        self.merger.add("spam", "A")
        self.merger.add("spam", "A")
        self.assertEqual(self.flushed, [("spam", ["A"])])
        self.scheduler.run_all()
        self.assertEqual(self.flushed, [("spam", ["A"]), ("spam", ["A"])])

    def test_stale_timer_does_not_flush_new_batch(self):
        self.merger.add("hi", "A")
        self.merger.add("hi", "A")  # 立即输出旧行并开始新一批
        self.merger.add("hi", "B")  # 合并进新一批
        self.scheduler.run_all()
        self.assertEqual(
            self.flushed, [("hi", ["A"]), ("hi", ["A", "B"])])

    def test_three_accounts_merge_in_order(self):
        self.merger.add("msg", "A")
        self.merger.add("msg", "B")
        self.merger.add("msg", "C")
        self.scheduler.run_all()
        self.assertEqual(self.flushed, [("msg", ["A", "B", "C"])])


if __name__ == "__main__":
    unittest.main()
