"""模拟个人中心已登录、普通请求仍返回未登录的情况。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "src"))


def run(tmp):
    os.environ["XXT_HOME"]=str(tmp)
    import browser
    import config
    import login
    import xxt_jobs as flow

    mode="native"
    paths=[]
    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            path=self.path.split("?")[0]
            dest=self.headers.get("Sec-Fetch-Dest","")
            paths.append((path,dest))
            data={"result":"1","channelList":[{"content":{
                "id":"2","cpi":"3","course":{"data":[{"id":"9","name":"模拟课程"}]}}}]}
            signed="fixture=current" in self.headers.get("Cookie","")
            page=path=="/"
            if page:
                content="<html><body>我的课程 <a>退出登录</a>"
                if mode=="observed":
                    content+='<script>fetch("/courses?from=page")</script>'
                content+="</body></html>"
            else:
                valid=signed and (dest=="document" if mode=="native" else self.path.endswith("?from=page"))
                content=json.dumps(data if valid else {"result":0})
            body=content.encode()
            self.send_response(200)
            self.send_header("Content-Type",("text/html" if page else "application/json")+"; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self,*args):
            pass

    with ThreadingHTTPServer(("127.0.0.1",0), Site) as httpd:
        threading.Thread(target=httpd.serve_forever,daemon=True).start()
        home=f"http://127.0.0.1:{httpd.server_port}/"
        config.HOME_URL=home
        config.COURSE_LIST_API=home+"courses"
        with browser.open_context(headless=True,manual=True) as ctx:
            ctx.add_cookies([{"name":"fixture","value":"current","url":home,"expires":2000000000}])
            ctx.add_cookies([{"name":"extra","value":"current","url":home}])
            assert browser.save_login_state(ctx)

        saved=json.loads(config.STATE_JSON.read_text("utf8"))
        for cookie in saved["cookies"]:
            if cookie["name"]=="fixture":
                cookie["value"]="old"
        config.write_json(config.STATE_JSON,saved)
        original=browser.open_context
        def silent(**options):
            assert options.get("headless") is True, "意外弹出了登录窗口"
            return original(**options)
        with patch.object(browser,"open_context",side_effect=silent):
            with flow.session() as (ctx,courses):
                assert courses[0]["course_id"]=="9"
                assert any(c["value"]=="current" for c in ctx.cookies() if c["name"]=="fixture")
                assert ("/courses","document") in paths
            print("PASS 现有会话优先，接口误报时同一浏览器能读取课程，不弹登录页。")
            mode="observed"
            paths.clear()
            with flow.session(interactive=False) as (ctx,courses):
                assert courses[0]["course_id"]=="9"
                assert ("/courses","document") not in paths
                assert ("/courses","empty") in paths
            print("PASS 后台同步能复用个人中心已经加载的课程响应。")

        mode="native"
        with original(headless=True,manual=True) as ctx:
            page=browser.first_page(ctx)
            page.goto(home)
            messages=[]
            courses=login.wait(ctx,messages.append,lambda:False,timeout_sec=5)
            assert courses and any("无需退出" in item for item in messages)
            assert not login.recheck()
        assert not any("logout" in path for path,_ in paths)
        httpd.shutdown()
        print("PASS 已打开的个人中心能继续同步，全程无退出登录请求。")


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="_xxt_signin_") as folder:
        run(Path(folder))
