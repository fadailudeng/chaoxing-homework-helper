"""用本地页面在 Edge 中跑完整草稿流程，不连接外部网站。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def test_flow(tmp):
    os.environ["XXT_HOME"] = str(tmp)
    from playwright.sync_api import sync_playwright
    import browser
    import config
    import drafts
    import server
    import web_ai
    import xxt_jobs as jobs
    from draft_sample import fixture, make_page, response, QUESTIONS, WORK_URL

    data, saved, ref = fixture()
    sheet = drafts.prepare(data, saved, ref)
    config.ensure_dirs()
    config.write_json(config.RESULT_JSON, data)
    config.write_json(config.TASKS_JSON, saved)
    port = server.serve(0, open_window=False, block=False)
    base = f"http://127.0.0.1:{port}"
    out = ROOT / "debug"
    out.mkdir(exist_ok=True)
    errors, launches, work_state, asked = [], [], {}, []
    closed = threading.Event()
    ready = threading.Event()
    refreshed = threading.Event()

    chat = """<!doctype html><meta charset=utf-8><title>测试聊天窗口</title>
    <textarea id="chat" placeholder="输入消息"></textarea>
    <script>
    document.querySelector('#chat').onkeydown=e=>{
      if(e.key!=='Enter')return;
      e.preventDefault();
      console.log('sent');
      const answer=document.createElement('div');
      answer.className='ds-markdown';
      answer.style.whiteSpace='pre-wrap';
      answer.textContent=ANSWER;
      document.body.append(answer);
    };
    </script>""".replace('ANSWER', json.dumps(response(sheet.code), ensure_ascii=False))
    live = make_page(list(reversed(QUESTIONS))).replace("本题稍后会改。","这道题已经更新。")

    class WorkWindow:
        def __init__(self, ctx):
            self.ctx = ctx

        def __getattr__(self, name):
            return getattr(self.ctx, name)

        def wait_for_event(self, name, timeout):
            assert name=="close" and timeout==0
            page = self.ctx.pages[0]
            work_state.update(page.evaluate("""() => ({
              choices:[101,102,103,107].map(i=>document.getElementById('answer'+i).value),
              text:[...document.querySelectorAll('textarea')].map(e=>[e.id || e.className,e.value]),
              submits,saves,open:!window.closed
            })"""))
            ready.set()
            assert closed.wait(25), "界面测试没有发出关闭指令"
            return None

    @contextmanager
    def local_context(**kw):
        chatting = bool(kw.get("profile_dir"))
        launches.append("chat" if chatting else "work")
        assert kw["manual"] and not kw["headless"]
        with sync_playwright() as pw:
            edge = pw.chromium.launch(channel="msedge", headless=True)
            ctx = edge.new_context()
            page = ctx.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda msg: asked.append(msg.text) if msg.text=="sent" else None)
            def route(req):
                url = req.request.url
                if chatting and url == web_ai.SITES["deepseek"]["url"]:
                    req.fulfill(body=chat,content_type="text/html")
                elif not chatting and url == WORK_URL:
                    req.fulfill(body=live,content_type="text/html")
                else:
                    errors.append("非预期的网络请求")
                    req.abort()
            ctx.route("**/*", route)
            try:
                yield ctx if chatting else WorkWindow(ctx)
            finally:
                edge.close()

    with patch.object(browser, "open_context", side_effect=local_context), \
            patch.object(jobs, "start_scan", side_effect=lambda **kw: refreshed.set() or True) as refresh, \
            patch.object(os, "startfile") as external, sync_playwright() as pw:
        edge = pw.chromium.launch(channel="msedge",headless=True)
        page = edge.new_page(viewport=dict(width=1080,height=820))
        page.set_default_timeout(15000)
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base+"/") else route.abort())
        page.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>window.copied=text}})")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console",lambda m:errors.append(m.text) if m.type=="error" else None)
        try:
            page.goto(base+"/tasks")
            page.click('[data-copy="all"]')
            whole=page.evaluate("window.copied")
            assert whole.startswith("# 数据结构 · 栈和队列") and whole.endswith(drafts.answer_guide(sheet.code))
            assert whole.index("【Q10】") < whole.index("请逐题回答")
            assert whole.count("【作业码 ")==1 and "enc=sample" not in whole
            assert not launches and not external.called
            page.locator(".question [data-copy]").first.click()
            single=page.evaluate("window.copied")
            assert "作业码" not in single and "请逐题回答" not in single
            print("PASS 复制整份在题目末尾追加提示词与正确作业码，单题仍只复制原题。")
            page.click("[data-draft]")
            page.locator('#draftAsk:enabled').wait_for()
            page.screenshot(path=out/"_draft.png")
            page.click("#draftOpen")
            page.locator("#draftChatText").filter(has_text="已复制").wait_for()
            assert external.call_count==1 and not launches
            assert page.evaluate("window.copied") == sheet.prompt()
            assert "enc=sample" not in page.evaluate("window.copied")
            page.fill("#draftReply",response("BADCODE1"))
            page.locator("#draftError").wait_for()
            assert page.is_disabled("#draftApply") and not launches
            page.click("#draftClear")
            page.click("#draftAsk")
            page.locator(".draft-item").first.wait_for()
            assert asked==["sent"] and launches==["chat"], (asked,launches)
            assert page.locator(".draft-item").count()==10
            assert page.locator(".draft-item input:checked").count()==9
            assert not page.is_disabled("#draftApply")
            page.screenshot(path=out/"_matched.png")
            for width in (320,390,720,1080):
                page.set_viewport_size(dict(width=width,height=810))
                assert page.evaluate("""() => {
                  const dialog=document.querySelector('#draftDialog');
                  return dialog.scrollWidth<=dialog.clientWidth && document.documentElement.scrollWidth<=innerWidth &&
                         document.querySelector('#draftApply').getBoundingClientRect().bottom<=innerHeight;
                }"""),width
            print("PASS 只复制并打开、作业码校验、自动发问一次、回读答案和四种窗口宽度")
            page.locator('.draft-item textarea').nth(4).fill("手工修改\n<em>按纯文本写入</em>")
            page.locator('input[data-n="8"]').uncheck()
            page.click("#draftApply")
            page.locator("#draftReport").wait_for()
            assert ready.wait(8),errors
            assert "已填入 6 / 8 题" in page.locator("#draftReport").inner_text(),page.locator("#draftReport").inner_text()
            assert "Q7" in page.locator("#draftReport").inner_text() and "Q9" in page.locator("#draftReport").inner_text()
            assert work_state["choices"] == ["A","ABC","true","B"],work_state
            text=dict(work_state["text"])
            assert text["answerEditor104"]=="入栈" and text["answerEditor105"]=="出栈"
            assert text["answer105"]=="手工修改\n<em>按纯文本写入</em>"
            assert text["answer108"]=="保留我写的内容" and not text["answer109"]
            assert text["code-editor"]=="def size(items):\n    return len(items)"
            assert work_state["submits"]==work_state["saves"]==0 and work_state["open"]
            assert jobs.snapshot()["busy"] and not refresh.called
            page.screenshot(path=out/"_filled.png")
            closed.set()
            assert refreshed.wait(30), "作业窗口关闭后未刷新"
            refresh.assert_called_once_with(only_course_ids=["9"],reason="after_work")
            assert not errors,errors
            print("PASS 乱序题目、已有作答、改题、附件和取消勾选。实际填入 6 题，保存和提交均为 0 次，关窗后才刷新。")
        except Exception:
            print("FAIL",errors,launches,work_state)
            print(page.locator("#draftDialog").inner_text()[-450:])
            page.screenshot(path=out/"_failed.png")
            raise
        finally:
            closed.set()
            edge.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="_xxt_draft_") as folder:
        test_flow(Path(folder))
