"""在离线状态检查示例页和导出的单文件看板。"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import config
import parser
import report


def preview_data():
    """从示例页取测试用的课程，作业编号仅在本地测试中使用。"""
    html = (config.WEB_DIR / report.TEMPLATE).read_text("utf-8")
    raw = html.split(report.DATA_START, 1)[1].split(report.DATA_END, 1)[0]
    data = json.loads(raw)
    assert data.pop("demo")
    data["scanned_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for cid, course in enumerate(data["courses"], 1):
        course.update(course_id=str(cid), class_id=str(100+cid), cpi=f"test{cid}")
        for i, item in enumerate(course["homeworks"], 1):
            wid = str(cid*100+i)
            item.update(work_id=wid, url=f"{config.WORK_TASK_URL}?workId={wid}",
                        state_text=parser.STATE_TEXT[item["state"]])
            item.setdefault("is_expired", False)
        course["stats"] = parser.summarize(course["homeworks"])
    data["summary"] = parser.summarize([h for c in data["courses"] for h in c["homeworks"]])
    data["summary"].update(courses_total=len(data["courses"]), courses_scanned=len(data["courses"]))
    return data


def main():
    with TemporaryDirectory(prefix="_xxt_offline_") as tmp, sync_playwright() as pw:
        output = ROOT / "debug"
        output.mkdir(exist_ok=True)
        data = preview_data()
        data["courses"][0]["homeworks"][0]["title"] += " </script><b>文本</b>"
        board = report.render(data, Path(tmp) / "离线作业.html")
        edge = pw.chromium.launch(channel="msedge", headless=True)
        page = edge.new_page(viewport={"width": 1080, "height": 800}, offline=True)
        page.set_default_timeout(4500)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("request", lambda req: errors.append(req.url) if req.url.startswith("http") else None)
        try:
            for file in (config.WEB_DIR / report.TEMPLATE, board):
                page.goto(file.as_uri())
                page.locator(".item").first.wait_for()
                assert page.locator(".item").count() == 5
                if file == board:
                    assert "</script>" in page.locator(".item .title").first.inner_text()
                    assert page.locator(".item [data-work]").count() == 0
                    assert page.locator(".item a[href]").count() == 10
                else:
                    assert page.locator(".item a[href]").count() == 0
                    page.screenshot(path=output / "preview.png", full_page=True)
                page.click('[data-filter="urgent"]')
                assert page.locator(".item").count() == 2
                page.fill("#query", "英语 写作")
                assert page.locator(".item").count() == 1
                page.fill("#query", "英语 课后")
                assert "其他分类里有 1 份" in page.locator("#list").inner_text()
                page.click("#clearFilter")
                assert "Unit 4" in page.locator(".title").inner_text()
                page.click("#group")
                assert page.locator(".group-head").count() == 1
                assert not errors, errors
            print("PASS 离线预览和单文件看板均可搜索、筛选和分组，未发出网络请求。")
        finally:
            edge.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
