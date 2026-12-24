"""检查命令行、离线看板、导出格式和隐私设置。"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import config
import main as cli
import report
import scanner
import tasks
import xxt_jobs as jobs


class TestCommandLine(unittest.TestCase):
    def test_help_and_bad_limits_never_start_sync(self):
        with patch.object(jobs, "session") as session, redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            for argv, code in [(["--help"], 0), (["--max-courses", "0"], 2), (["--typo"], 2)]:
                with self.assertRaises(SystemExit) as result:
                    cli.main(argv)
                self.assertEqual(result.exception.code, code)
            session.assert_not_called()

    def test_check_never_opens_login_window(self):
        with patch.object(jobs, "session", return_value=nullcontext((None, []))) as session:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["check"]), 0)
            session.assert_called_once_with(interactive=False)

    def test_cli_reuses_manual_verification(self):
        with patch.object(jobs, "verify_in_browser") as verify, patch.object(jobs, "unblock_snapshot") as status:
            status.return_value = {"message": "完成", "phase": "done"}
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["unblock"]), 0)
            verify.assert_called_once_with()

    def test_scan_respects_limit_and_current_enrolment(self):
        courses = [{"course_id": "1"}]
        result = {"summary": {"courses_scanned": 1, "pending": 0}}
        with patch.object(jobs, "session", return_value=nullcontext((None, courses))), \
                patch.object(scanner, "scan_all", return_value=result) as scan, \
                patch.object(scanner, "save", return_value=result) as save, \
                patch.object(report, "render"), redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["scan", "--max-courses=1"]), 0)
            scan.assert_called_once_with(None, courses=courses, max_courses=1, skip_retired=False)
            save.assert_called_once_with(result, enrolled=courses)


class TestExports(unittest.TestCase):
    def test_links_in_text_and_options(self):
        question = {
            "body_text": "题干 https://mooc1.chaoxing.com/mooc-ans/mooc2/work/task?workId=123，后文",
            "options": ["https://i.chaoxing.com/path?x=1&amp;enc=sample。", "https://example.com/ref"],
        }
        text = tasks.to_markdown({"course_name": "示例课", "title": "练习", "questions": [question]})
        self.assertEqual(text.count("[学习通链接已省略]"), 2)
        self.assertIn("，后文", text)
        self.assertIn("https://example.com/ref", text)
        self.assertNotIn("enc=sample", text)
        self.assertNotIn("None", text)

    def test_reference_materials_are_preserved(self):
        ref = "https://www.chaoxing.com/book/intro"
        self.assertEqual(tasks.strip_work_links(ref), ref)

    def test_program_and_samples_keep_blank_lines(self):
        body = "first\n\n\n    next\n```"
        text = tasks.to_markdown({
            "course_name": "程序设计", "title": "文本排版",
            "questions": [{"sections": {"样例输入": body}, "code_template": body}],
        })
        self.assertEqual(text.count(f"````\n{body}\n````"), 2)

    def test_snapshot_keeps_display_fields_only(self):
        title = "</script><b>原文</b>"
        data = {"courses": [{"name": "示例课", "cpi": "private-value", "error": "private-value",
                             "homeworks": [{"state": "todo", "title": title, "answer_id": "private-value"}]}]}
        with tempfile.TemporaryDirectory() as tmp:
            html = report.render(data, Path(tmp) / "离线.html").read_text("utf-8")
        self.assertNotIn("private-value", html)
        self.assertNotIn(title, html)
        self.assertNotIn("<script src=", html)
        self.assertNotIn('href="app.css"', html)
        raw = html.split(report.DATA_START, 1)[1].split(report.DATA_END, 1)[0]
        saved = json.loads(raw)
        self.assertTrue(saved["courses"][0]["error"])
        self.assertEqual(saved["courses"][0]["homeworks"][0]["title"], title)
        self.assertNotIn("demo", saved)

    def test_raw_html_requires_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "RAW_HTML_DIR", Path(tmp)):
            with patch.object(config, "DEBUG_HTML", False):
                scanner._dump("sample", "<p>demo</p>")
            self.assertFalse(list(Path(tmp).iterdir()))
            with patch.object(config, "DEBUG_HTML", True):
                scanner._dump("sample", "<p>demo</p>")
            self.assertEqual((Path(tmp) / "sample.html").read_text("utf-8"), "<p>demo</p>")


if __name__ == "__main__":
    unittest.main()
