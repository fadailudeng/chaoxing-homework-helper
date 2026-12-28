"""用本地 302 和 160 道模拟题检查入口、最终作答页、填入及保留已有答案。"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from contextlib import ExitStack
from urllib.parse import urlsplit
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def run(tmp):
    os.environ["XXT_HOME"] = str(tmp)
    import browser
    import config
    import drafts
    import task_parser
    from draft_sample import choices, fixture, make_page, question, response

    routes, questions, replies, expected = [], [], {}, []
    for n in range(1, 161):
        kind = "单选题" if n <= 80 else "多选题" if n <= 120 else "判断题"
        control = choices(n, multi=kind=="多选题", judge=kind=="判断题")
        if n <= 120:
            fn = "addChoice" if n <= 80 else "addMultipleChoice"
            role = "radio" if n <= 80 else "checkbox"
            letter = "num_option" if n <= 80 else "num_option_dx"
            control += (f'<div class="answerBg" onclick="{fn}(this);" role="{role}" qid="{n}">'
                        f'<span class="{letter} choice{n}" data="D">D</span>'
                        '<div class="answer_p">链表</div></div>')
        questions.append(question(n, kind, f"模拟练习 {n}", control))
        if n <= 80:
            replies[n] = "ABCD"[n % 4]
        elif n <= 120:
            replies[n] = "BD" if n % 2 else "AC"
        else:
            replies[n] = "对" if n % 2 else "错"
        expected.append({"对":"true", "错":"false"}.get(replies[n],replies[n]))

    body = make_page(questions).replace('<form id="work">','<form id="work"><input type=hidden id="cpi" value="test">')
    path = "/mooc-ans/mooc2/work/"
    query = "?courseId=9&classId=12&cpi=test&workId=15&answerId=33&enc=sample"

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route == path+"task":
                routes.append("entry")
                self.send_response(302)
                self.send_header("Location", path+"dowork"+query)
                self.end_headers()
            elif route == path+"dowork":
                routes.append("answer")
                self.send_response(200)
                self.send_header("Content-Type","text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body.encode())
            else:
                self.send_response(204)
                self.end_headers()

        def do_POST(self):
            routes.append("post")
            self.send_error(405)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1",0), Site) as server, ExitStack() as cleanup:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        cleanup.callback(server.shutdown)
        entry = f"http://127.0.0.1:{server.server_port}{path}task"
        data, saved, ref = fixture()
        for record in (data["courses"][0]["homeworks"][0],saved["tasks"][0]):
            record.update(url=entry+query,answer_id="33")
        saved["tasks"][0].update(task_parser.parse_task_page(body))
        with patch.object(config, "WORK_TASK_URL", entry), browser.open_context(
                headless=True, manual=True, profile_dir=tmp/"edge") as ctx:
            page = browser.first_page(ctx)
            sheet = drafts.prepare(data,saved,ref)
            copy = drafts.with_copy_guides(data,saved)["tasks"][0]["copy_guide"]
            assert copy.endswith(f"【作业码 {sheet.code}】")
            parsed = sheet.preview(response(sheet.code,reversed(list(replies.items()))))
            answers = sheet.validate(parsed)
            assert len(answers)==160
            page.goto(entry+query,wait_until="domcontentloaded")
            assert routes==["entry","answer"] and urlsplit(page.url).path.endswith("/dowork")
            assert page.locator('.answerBg').count()==560
            report = drafts.apply_to_page(page,sheet,answers)
            assert report["filled"]==160,report["report"][:3]
            actual = page.locator('div.questionLi input[id^="answer"]:not([id^="answertype"])').evaluate_all(
                'els => els.map(el => el.value)')
            assert len(actual)==160 and actual==expected
            again = drafts.apply_to_page(page,sheet,answers)
            assert again["filled"]==0 and all("保留" in r["reason"] for r in again["report"])
            assert not page.is_closed() and page.evaluate("saves===0 && submits===0")
            assert routes==["entry","answer"]
            print("PASS task 302 到 dowork，560 个选项，逐题核对 160/160，重复填入 0，保存 0，提交 0，POST 0。")


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="_xxt_redirect_") as tmp:
        run(Path(tmp))
