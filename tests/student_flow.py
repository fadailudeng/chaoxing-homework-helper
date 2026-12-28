"""在 Edge 中用模拟课程测试登录、同步、搜索、看题和返回作业看板。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
sys.stdout.reconfigure(encoding="utf-8")


def verify(temp):
    os.environ["XXT_HOME"]=str(temp)
    from playwright.sync_api import sync_playwright
    import browser
    import config
    import scanner
    import server
    import xxt_jobs as jobs
    from test_task_parser import page as make_page, INLINE_CHOICE_Q, NESTED_PROGRAM_Q
    from preview_ui import preview_data
    sample=preview_data()
    courses=[{k:v for k,v in c.items() if k!="homeworks"} for c in sample["courses"]]
    records=[]
    signed_in=False
    changed=False
    requests=[]
    code_html=make_page(INLINE_CHOICE_Q,NESTED_PROGRAM_Q)

    def official_response(url, **kw):
        requests.append(url)
        if not url.startswith(config.WORK_TASK_URL+"?"):
            raise AssertionError("unexpected external request")
        return SimpleNamespace(text=lambda:code_html,status=200)
    def list_courses(ctx):
        if not signed_in:
            raise scanner.LoginRequired("请登录")
        return courses
    def login(url,**kw):
        nonlocal signed_in
        assert url==config.HOME_URL
        signed_in=True
    def manual(url,**kw):
        nonlocal changed
        assert url.startswith(config.WORK_TASK_URL)
        changed=True
    @contextmanager
    def mock_browser(**kwargs):
        ctx=MagicMock()
        page=MagicMock()
        page.is_closed.return_value=False
        page.goto.side_effect=manual if jobs._operation=="homework" else login
        ctx.pages=[page]
        ctx.request.get.side_effect=official_response
        ctx.storage_state.return_value={"cookies":[]}
        yield ctx

    def scan_course(ctx,page,course,**kw):
        records.append(course["course_id"])
        if jobs._state.get("reason")=="auto":
            jobs._cancel.wait(8)
        source=next(c for c in sample["courses"] if c["course_id"]==course["course_id"])
        items=[dict(h,url=h["url"]+"&enc=fakeToken") for h in source["homeworks"]]
        if changed and course["course_id"]=="1":
            items[0].update(state="grading",state_text="待批阅")
        return items,None

    port=server.serve(0,open_window=False,block=False)
    base=f"http://127.0.0.1:{port}"
    shot=ROOT/"debug"
    shot.mkdir(exist_ok=True)
    errors=[]
    def wait_for(page,expr):
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            if page.evaluate(expr):
                return
            page.wait_for_timeout(100)
        raise AssertionError("界面没有进入预期状态 " + expr)

    with patch.object(browser,"open_context",side_effect=mock_browser), \
         patch.object(scanner,"fetch_course_list",side_effect=list_courses), \
         patch.object(scanner,"scan_course",side_effect=scan_course), \
         patch.object(scanner,"init_headers",return_value={}), \
         patch.object(config,"speed_preset",return_value=((0,0),(0,0))), \
         patch.object(os,"startfile") as external, sync_playwright() as pw:
        edge=pw.chromium.launch(channel="msedge",headless=True)
        page=edge.new_page(viewport={"width":1080,"height":800})
        page.set_default_timeout(6000)
        page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(base+"/")
                   else route.abort())
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.on("console",lambda msg: errors.append(msg.text) if msg.type=="error" else None)
        page.add_init_script("""Object.defineProperty(navigator,"clipboard",{value:{
          writeText:async t=>{window.testCopy=t;}}});""")
        try:
            page.goto(base+"/?startup=1")
            page.locator("#begin").wait_for()
            assert not records and not signed_in
            page.click("#begin")
            wait_for(page,"document.querySelectorAll('.item').length===5 && !appState.busy")
            assert records==["1","2","3"] and signed_in
            assert "第八章" in page.locator(".item .title").first.inner_text()
            assert page.locator(".item").last.inner_text().find("未标明")!=-1
            page.press("body", "/")
            assert page.evaluate("document.activeElement.id==='query'")
            page.fill("#query", "英语   课后")
            assert "其他分类里有 1 份" in page.locator("#list").inner_text()
            page.click("#clearFilter")
            assert page.locator(".item").count()==1
            assert page.locator("#query").input_value()=="英语   课后"
            page.fill("#query", "")
            page.click('[data-filter="pending"]')
            print("PASS 首次登录、时间排序、组合搜索和跨分类查看")
            for width in [320,360,390,500,660,661,768,820,1020,1120]:
                page.set_viewport_size({"width":width,"height":780})
                assert page.evaluate("""document.documentElement.scrollWidth<=innerWidth &&
                    [...document.querySelectorAll('.item .row-actions')].every(e=>e.getBoundingClientRect().right<=innerWidth)"""),width
            page.click('[data-filter="urgent"]')
            assert page.locator(".item").count()==2
            page.click('[data-filter="all"]')
            assert page.locator(".item").count()==11
            page.fill("#query","二叉树")
            assert page.locator(".item").count()==2
            page.fill("#query","")
            page.click("#group")
            assert page.locator(".group-head").count()==3
            page.click("#group")
            page.click('[data-filter="pending"]')
            print("PASS 10 种窗口宽度、筛选、搜索、课程分组")
            page.click("#more")
            page.click("#auto")
            wait_for(page,"!appState.auto_sync")
            page.click("#btnPick")
            page.locator(".course-option").first.wait_for()
            page.screenshot(path=shot/"_picker.png")
            page.click("#pkNone")
            assert page.locator("#pkSave").is_disabled()
            page.locator(".course-option").nth(1).click()
            page.click("#pkSave")
            wait_for(page,"appState.selected_count===1 && !appState.busy && document.querySelectorAll('.old').length===3")
            assert records==["1","2","3","2"],records
            oldrev=jobs.snapshot()["revision"]
            page.click("#btnScan")
            wait_for(page,f"appState.revision!=='{oldrev}' && !appState.busy")
            assert records==["1","2","3","2","2"],records
            print("PASS 选课后同步、主按钮复用和缓存保留")
            page.fill("#query","第八章")
            page.locator("[data-question]").first.click()
            page.locator(".question").first.wait_for(timeout=12000)
            assert page.locator(".qcard").count()==1
            assert len(requests)==1 and "workId=101" in requests[0]
            assert "fakeToken" not in page.locator("body").inner_text()
            page.screenshot(path=shot/"_questions.png")
            page.locator("[data-copy=all]").first.click()
            text=page.evaluate("window.testCopy")
            cleaned=page.evaluate("""clean('https://mooc1.chaoxing.com/mooc-ans/mooc2/work/task?workId=123，后文 https://i.chaoxing.com/abc?x=1&amp;enc=sample。')""")
            assert cleaned=="[学习通链接已省略]，后文 [学习通链接已省略]。",cleaned
            assert "fakeToken" not in text and "https://mooc1" not in text and "第 1 题" in text and "代码模板" in text
            page.locator(".question [data-copy]").first.click()
            single=page.evaluate("window.testCopy")
            assert len(single)<len(text)
            assert "【作业码 " in text and "【作业码 " not in single
            assert text.index("代码模板") < text.index("请逐题回答") < text.index("【作业码 ")
            page.locator("[data-ai=deepseek]").click()
            page.wait_for_timeout(350)
            assert external.call_count==1 and page.evaluate("window.testCopy")==single
            page.set_viewport_size({"width":360,"height":780})
            page.screenshot(path=shot/"_questions-mobile.png")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.set_viewport_size({"width":1080,"height":800})
            page.click("#homeNav")
            page.locator("[data-question]").first.click()
            page.locator(".question").first.wait_for()
            assert len(requests)==1
            print("PASS 单份读取、重开走缓存、复制不泄露链接、AI 入口不改剪贴板")
            page.click("#btnTasks")
            page.locator("#go").wait_for()
            wait_for(page,"!document.getElementById('go').disabled")
            assert "5 份" in page.locator("#go").inner_text()
            page.click("#options")
            page.check("#expired")
            assert "6 份" in page.locator("#go").inner_text()
            page.uncheck("#expired")
            page.fill("#maxn","2")
            assert "2 份" in page.locator("#go").inner_text()
            page.click("#go")
            wait_for(page,"document.querySelectorAll('.qcard').length===2 && !appState.busy")
            assert len(requests)==3
            page.click("#homeNav")
            page.locator(".item").first.wait_for()
            assert page.input_value("#query")=="第八章"
            page.fill("#query","")
            page.locator(".row-actions [data-work]").first.click()
            wait_for(page,"document.querySelectorAll('.item').length===4 && !appState.busy")
            assert records[-1]=="1" and jobs.get_selection()==["2"]
            page.click('[data-filter="grading"]')
            assert page.locator(".item").count()==3
            print("PASS 题目份数与上限、关作业后自动更新单课、保留选课")
            page.click("#more")
            page.click("#btnClean")
            page.check("#clOpt")
            wait_for(page,"document.querySelector('#clList').textContent.includes('raw_html')")
            page.click("#clGo")
            wait_for(page,"appState.clean_pending")
            page.click("#more")
            page.click("#btnClean")
            page.click("#clGo")
            wait_for(page,"!appState.clean_pending")
            assert config.STATE_JSON.is_file() and config.RESULT_JSON.is_file()
            assert not errors,errors
            print("PASS 清理预览和撤销，页面无运行错误")
            jobs.remember(auto_sync=True,course_ids=[],last_auto=0)
            jobs._set(data=dict(jobs.snapshot()["data"],scanned_at="2020-01-01 00:00:00"))
            page.goto(base+"/?startup=1")
            wait_for(page,"appState.operation==='scan' && appState.scan_reason==='auto'")
            page.locator('.row-actions [data-work]').first.click()
            wait_for(page,"appState.scan_reason==='after_work' && !appState.busy")
            assert records[-2:]==["1","2"],records
            assert not errors,errors
            print("PASS 启动时过期数据自动同步，打开作业优先，关窗只更新指定课程")
        except Exception:
            print("页面错误",errors)
            print("状态",jobs.snapshot()["phase"],jobs.task_snapshot()["phase"])
            page.screenshot(path=shot/"_test-failure.png",full_page=True)
            raise
        finally:
            edge.close()


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="_xxt_edge_") as tmp:
        verify(tmp)
