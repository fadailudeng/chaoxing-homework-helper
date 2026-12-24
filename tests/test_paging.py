"""检查作业列表翻页和去重。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.stdout.reconfigure(encoding="utf-8")

import config  # noqa: E402
import scanner  # noqa: E402

FULL = config.PAGE_SIZE_GUESS


def item(wid, title="作业"):
    return {"work_id": wid, "title": title, "status_raw": "未交"}


class TestHasMore(unittest.TestCase):
    def test_full_page_continues(self):
        """满页时检查下一页。"""
        self.assertTrue(scanner._has_more([item(str(i)) for i in range(FULL)], 1, 1))

    def test_partial_page_stops(self):
        """页码没有指向下一页且当前页未满时停止。"""
        self.assertFalse(scanner._has_more([item(str(i)) for i in range(3)], 1, 1))

    def test_empty_page_stops(self):
        self.assertFalse(scanner._has_more([], 1, 1))

    def test_page_counter_wins_when_present(self):
        """即使本页未满，分页栏也可能指向下一页。"""
        self.assertTrue(scanner._has_more([item("1")], 3, 1))

    def test_full_page_on_last_page_asks_once_more(self):
        """末页刚好满页时，允许再读取一次。"""
        self.assertTrue(scanner._has_more([item(str(i)) for i in range(FULL)], 2, 2))


class TestItemKey(unittest.TestCase):
    def test_work_id_preferred(self):
        self.assertEqual(scanner._item_key(item("123")), "id:123")

    def test_fallback_to_title_and_status(self):
        self.assertEqual(
            scanner._item_key({"title": "第一章", "status_raw": "未交"}), "t:第一章|未交"
        )


class TestDedupBehaviour(unittest.TestCase):
    """识别接口重复返回的作业。"""

    def test_repeated_page_means_stop(self):
        seen = {"id:1", "id:2"}
        page = [item("1"), item("2")]
        fresh = [it for it in page if scanner._item_key(it) not in seen]
        self.assertEqual(fresh, [], "整页重复应当被识别为『没有更多页』")

    def test_new_page_means_continue(self):
        seen = {"id:1", "id:2"}
        page = [item("3")]
        fresh = [it for it in page if scanner._item_key(it) not in seen]
        self.assertEqual(len(fresh), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
