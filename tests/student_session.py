"""用本地测试页检查 Edge 会话复用和窗口关闭后的更新。"""
import os
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
sys.stdout.reconfigure(encoding="utf-8")


def main(root):
    os.environ["XXT_HOME"]=str(root)
    import browser
    import config
    import scanner
    import xxt_jobs as jobs

    received=threading.Event()
    retired=threading.Event()

    class MockSite(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/task?") and "offline_fixture=example" in self.headers.get("Cookie",""):
                received.set()
            body=b'<title>Local fixture</title><body>Mock assignment</body>'
            self.send_response(200)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Content-Type","text/html;charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self,*args):
            pass

    with ThreadingHTTPServer(("127.0.0.1",0),MockSite) as remote:
        threading.Thread(target=remote.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{remote.server_port}"
        config.WORK_TASK_URL=base+"/task"
        url=config.WORK_TASK_URL+"?workId=1"
        config.ensure_dirs()
        with browser.open_context(headless=True,manual=True) as ctx:
            ctx.add_cookies([{"name":"offline_fixture","value":"example","url":base+"/"}])
            assert browser.save_login_state(ctx)
        with browser.open_context(headless=True,manual=True,profile_dir=browser.preview_profile()) as ctx:
            assert not ctx.cookies(base), "临时预览目录误用了正式会话"

        original=browser.open_context
        @contextmanager
        def headless(**kw):
            assert kw=={"headless":False,"manual":True}
            with original(headless=True,manual=True) as ctx:
                page=browser.first_page(ctx)
                page.on("load",lambda:ctx.close() if page.url==url else None)
                yield ctx
            retired.set()
        course=dict(course_id="1",class_id="2",cpi="3",name="示例课",
                    homeworks=[dict(work_id="1",url=url,state="todo",title="示例作业")])
        jobs._set(data=dict(courses=[course]))
        with patch.object(browser,"open_context",side_effect=headless), \
             patch.object(jobs,"start_scan",return_value=True) as refresh:
            error=jobs.open_homework(url)
            assert error is None,error
            deadline=time.monotonic()+15
            while jobs.snapshot()["busy"] and time.monotonic()<deadline:
                time.sleep(.1)
            assert received.is_set(), "没有收到本地模拟会话"
            assert not jobs.snapshot()["busy"], "窗口关闭后未释放"
            refresh.assert_called_once_with(only_course_ids=["1"],reason="after_work")
        remote.shutdown()
    print("PASS 独立预览无登录信息，实际 Edge 作答窗口复用合成会话，关闭后释放并触发单课更新")


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="_xxt_session_",ignore_cleanup_errors=True) as tmp:
        main(tmp)
