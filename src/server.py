"""通过本机回环地址提供看板、题目本和桌面操作。"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import cleanup
import config
import drafts
import login
import tasks
import web_ai
import xxt_jobs as flow
from xxt_jobs import _set, _homework_open, get_courses, task_index, task_snapshot, unblock_snapshot

DEFAULT_PORT = 17321
_FILES = {
    "/": ("ui.html", "text/html"), "/index.html": ("ui.html", "text/html"),
    "/tasks": ("题目.html", "text/html"), "/tasks.html": ("题目.html", "text/html"),
    "/app.css": ("app.css", "text/css"), "/common.js": ("common.js", "text/javascript"),
    "/drafts.js": ("drafts.js", "text/javascript"),
    "/desktop.js": ("desktop.js", "text/javascript"),
    "/board.js": ("board.js", "text/javascript"), "/questions.js": ("questions.js", "text/javascript"),
}

_NOT_FOUND_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>页面不存在 · 学习通作业助手</title>
<style>
  body{margin:0;background:#eef2f7;color:#1f2328;min-height:100vh;padding:24px;
    display:flex;align-items:center;justify-content:center;
    font:14px/1.7 "Microsoft YaHei UI","Microsoft YaHei",system-ui,sans-serif}
  .box{background:#fff;border:1px solid #dfe5ec;border-radius:14px;padding:26px 30px;
    max-width:580px;box-shadow:0 12px 34px rgba(15,23,42,.09)}
  h1{margin:0 0 2px;font-size:19px}
  .code{color:#6b7280;font-size:12.5px;margin-bottom:16px;word-break:break-all}
  .why{background:#fff7ed;border:1px solid #fed7aa;color:#9a3412;border-radius:9px;
    padding:12px 14px;font-size:13.5px;margin:0 0 16px}
  .why b{color:#9a3412}
  .row{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
  a{color:#2f6fbd;text-decoration:none;font-weight:600;font-size:14px}
  a:hover{text-decoration:underline}
  button{font-family:inherit;font-size:13px;border:1px solid #dfe5ec;background:#fff;
    border-radius:8px;padding:7px 15px;cursor:pointer;color:#1f2328}
  button:hover{background:#f6f8fb}
</style>
</head>
<body>
<div class="box">
  <h1>找不到这个页面</h1>
  <div class="code">404 &nbsp;·&nbsp; 学习通作业助手</div>
  __HINT__
  <div class="row">
    <a href="/">← 回作业看板</a>
    <button onclick="try{window.close()}catch(e){}">关闭本窗口</button>
  </div>
</div>
</body>
</html>
"""


# 客户端只能传站点编号，网址由服务端指定。
AI_SITES = web_ai.SITES


def code_fingerprint() -> str:
    digest = hashlib.sha256()
    if config.FROZEN:
        exe = Path(sys.executable).stat()
        digest.update(f"{exe.st_mtime_ns}:{exe.st_size}".encode())
    else:
        for path in sorted(Path(__file__).parent.glob("*.py")):
            digest.update(path.read_bytes())
    digest.update(str(config.ROOT.resolve()).encode())
    return digest.hexdigest()[:16]


_FINGERPRINT = code_fingerprint()
_STORE_ID = hashlib.sha256(str(config.ROOT.resolve()).lower().encode()).hexdigest()[:16]


def snapshot(since=None):
    return dict(flow.snapshot(since), fingerprint=_FINGERPRINT, store_id=_STORE_ID,
                version=config.VERSION)


def _number(value):
    try:
        n = int(value or 0)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _is_homework_url(url: str) -> bool:
    return tasks.is_homework_url(url)


def _start_response(started):
    return {"started": started, "error": None if started else flow.busy_error()}


def _scan(payload):
    if payload.get("auto") is True:
        started = flow.start_scan(reason="auto")
        return {"started": started, "skipped": not started}
    settings = {}
    ids = None
    if "course_ids" in payload:
        raw = payload["course_ids"]
        if not isinstance(raw, list) or any(not isinstance(x, (int, str)) for x in raw):
            return {"started": False, "error": "请选择要同步的课程。"}
        # 空列表表示同步全部课程，未传此参数时沿用上次选择。
        ids = list(dict.fromkeys(str(x) for x in raw))
        settings["course_ids"] = ids
    speed = payload.get("speed")
    if isinstance(speed, str) and speed in config.SPEED_PRESETS:
        settings["speed"] = speed
    else:
        speed = flow.get_speed()
    started = flow.start_scan(_number(payload.get("max_courses")), ids, speed, settings=settings)
    return dict(_start_response(started), course_ids=flow.get_selection(), speed=speed)


def _open_site(url):
    if url not in [s["url"] for s in AI_SITES.values()]:
        return {"ok": False, "error": "不支持这个网址。"}
    os.startfile(url)
    return {"ok": True}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address):
        super().__init__(address, Handler)
        self.finished = threading.Event()
        self.clients_lock = threading.Lock()
        self.clients: dict[str, float] = {}
        self.last_seen = time.monotonic()
        self.had_client = False
        self.pending_cleanup = None

    def visit(self, client, leave=False):
        if not client or len(client) > 80:
            return
        with self.clients_lock:
            self.last_seen = time.monotonic()
            self.had_client = True
            if leave:
                self.clients.pop(client, None)
            else:
                self.clients[client] = self.last_seen

    def unattended(self):
        with self.clients_lock:
            now = time.monotonic()
            # 正常导航会触发 pagehide，后台窗口未必按时发送心跳。
            if not self.had_client:
                return now - self.last_seen > 180
            return now - self.last_seen > (240 if self.clients else 6)


class Handler(BaseHTTPRequestHandler):
    server_version = f"XXTHelper/{config.VERSION}"

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            if status == 200:
                self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; "
                                 "base-uri 'none'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass

    def _json(self, obj, status=200):
        self._send(status, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _file(self, path: Path, ctype: str):
        try:
            self._send(200, path.read_bytes(), ctype)
        except OSError:
            self._not_found(path.name)

    def _not_found(self, what: str = "") -> None:
        """Edge 应用窗口没有后退按钮，错误页需提供返回看板的入口。"""
        hint = ""
        if str(what).startswith("/tasks"):
            hint = '<p class="why">请从看板重新打开题目本。若刚更新过助手，请先重启助手。</p>'
        body = _NOT_FOUND_PAGE.replace("__HINT__", hint)
        self._send(404, body.encode("utf-8"), "text/html; charset=utf-8")

    def _local(self, post=False):
        port = self.server.server_address[1]
        host = self.headers.get("Host")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        origin = self.headers.get("Origin")
        if origin:
            return origin == f"http://{host}"
        if not post:
            return self.headers.get("Sec-Fetch-Site") != "cross-site" or not self.path.startswith("/api/")
        return self.path == "/api/shutdown" and self.headers.get("X-XXT-Client") == "launcher"

    def do_GET(self):  # noqa: N802
        if not self._local():
            return self._json({"error": "仅支持在本机助手中查看。"}, 403)
        path, _, query = self.path.partition("?")
        args = parse_qs(query)
        since = args.get("since", [None])[0]
        if path in _FILES:
            name, kind = _FILES[path]
            self._file(config.WEB_DIR / name, kind + "; charset=utf-8")
        elif path == "/api/state":
            self.server.visit(args.get("client", [None])[0])
            self._json(dict(snapshot(since), clean_pending=self.server.pending_cleanup is not None))
        elif path == "/api/courses":
            self._json(get_courses())
        elif path == "/api/tasks":
            self._json(task_index())
        elif path == "/api/tasks/state":
            self._json(task_snapshot(since))
        elif path == "/api/unblock/state":
            self._json(unblock_snapshot())
        elif path == "/api/ai-sites":
            self._json(AI_SITES)
        elif path == "/api/clean/survey":
            self._json(cleanup.survey(include_optional=args.get("optional") == ["1"]))
        elif path == "/icon.png":
            self._file(config.ASSETS_DIR / "app_icon.png", "image/png")
        elif path in ("/icon.ico", "/favicon.ico"):
            self._file(config.ASSETS_DIR / "app.ico", "image/x-icon")
        else:
            self._not_found(path)

    def do_POST(self):  # noqa: N802
        if not self._local(post=True):
            return self._json({"ok": False, "error": "请在助手窗口内操作。"}, 403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            limit = 2_000_000 if self.path in ("/api/draft/preview", "/api/draft/fill") else 131072
            if length < 0 or length > limit:
                raise ValueError()
            payload = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(payload, dict):
                raise ValueError()
        except (ValueError, UnicodeError):
            return self._json({"ok": False, "error": "请求内容无效。"}, 400)
        try:
            result = self._action(self.path.partition("?")[0], payload)
        except drafts.DraftError as exc:
            return self._json({"ok": False, "error": str(exc)})
        except OSError:
            return self._json({"ok": False, "error": "操作失败，请确认本地文件能正常打开和保存。"})
        if result is None:
            return self._json({"ok": False, "error": "请重新打开学习通作业助手。"}, 404)
        self._json(result)

    def _action(self, route, payload):
        if route == "/api/leave":
            client = payload.get("client")
            if isinstance(client, str):
                self.server.visit(client, leave=True)
            return {"ok": True}
        if route == "/api/shutdown":
            if not flow.reserve("closing"):
                return {"ok": False, "busy": True, "error": flow.busy_error()}
            threading.Timer(0.3, self.server.finished.set).start()
            return {"ok": True}
        if route == "/api/preferences":
            if not isinstance(payload.get("auto_sync"), bool):
                return {"ok": False, "error": "设置无效。"}
            flow.remember(auto_sync=payload["auto_sync"])
            return {"ok": True}
        if route == "/api/draft/prepare":
            sheet = flow.draft_sheet(payload, preparing=True)
            return {"ok": True, "sheet": sheet.code, "prompt": sheet.prompt(),
                    "total": len(sheet.questions), "skipped": sum(bool(r) for r in sheet.skips)}
        if route == "/api/draft/preview":
            sheet = flow.draft_sheet(payload)
            return {"ok": True, "items": sheet.preview(payload.get("text"))}
        if route == "/api/draft/ask":
            return web_ai.start(payload, flow.draft_sheet(payload))
        if route in ("/api/draft/status", "/api/draft/stop"):
            return web_ai.status(payload, stop=route.endswith("/stop"))
        if route == "/api/draft/fill":
            return flow.fill_draft(payload)
        if route == "/api/homework/open":
            error = flow.open_homework(payload.get("url"))
            return {"ok": not error, "error": error}
        if route == "/api/open-url":
            return _open_site(payload.get("url"))
        if route == "/api/tasks/folder":
            config.TASKS_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(config.TASKS_DIR))
            return {"ok": True}
        if route == "/api/courses/refresh":
            return get_courses(force=True)
        if route == "/api/login/recheck":
            return {"ok": True, "checking": login.recheck()}
        if route == "/api/scan":
            return _scan(payload)
        if route == "/api/scan/cancel":
            return {"ok": flow.stop_scan()}
        if route == "/api/scan/interrupt-auto":
            ok = flow.interrupt_auto()
            return {"ok": ok, "error": None if ok else flow.busy_error()}
        if route == "/api/tasks/fetch":
            url = payload.get("url")
            if "url" in payload and (not _is_homework_url(url) or not flow._course_for(url)[0]):
                return {"started": False, "error": "这份作业已变更，请先同步作业。"}
            speed = payload.get("speed")
            if not isinstance(speed, str) or speed not in config.SPEED_PRESETS:
                speed = flow.get_speed()
            started = flow.start_task_fetch(payload.get("include_expired") is True,
                                            _number(payload.get("max_items")), speed, url)
            return _start_response(started)
        if route == "/api/unblock":
            return _start_response(flow.start_unblock())
        if route == "/api/clean-cache":
            if snapshot("none")["busy"]:
                return {"ok": False, "busy": True, "error": flow.busy_error()}
            self.server.pending_cleanup = (None if payload.get("cancel") is True
                                           else payload.get("include_optional") is True)
            return {"ok": True}
        return None

    def log_message(self, *args):
        pass


def open_app_window(url: str) -> bool:
    """用 Edge 应用窗口显示看板。"""
    edge = config.find_edge()
    if not edge:
        return False
    try:
        config.WEBVIEW_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(  # noqa: S603
            [
                edge,
                f"--app={url}",
                "--window-size=1120,820",
                f"--user-data-dir={config.WEBVIEW_PROFILE_DIR}",
                "--no-first-run",
                "--no-default-browser-check",
            ],
            close_fds=True,
        )
        return True
    except Exception:  # noqa: BLE001
        return False


def _running_info(port):
    if not port:
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=1) as resp:
            if not resp.headers.get("Server", "").startswith("XXTHelper/"):
                return None
            info = json.loads(resp.read())
        if not isinstance(info, dict) or "phase" not in info or "log" not in info:
            return None
        # 旧版没有统一的忙碌标记，需分别检查读题和验证状态。
        if "busy" not in info:
            for name in ("tasks", "unblock"):
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/{name}/state",
                                                timeout=2) as response:
                        if json.load(response).get("running"):
                            info["busy"] = True
                except (OSError, ValueError):
                    info["busy"] = True
        return info
    except (OSError, ValueError):
        return None


def _already_running(port):
    return _running_info(port) is not None


def _should_take_over(info):
    if not info or info.get("fingerprint") == _FINGERPRINT:
        return False
    return not any(info.get(k) for k in ("busy", "running", "homework_open", "operation"))


def _stop_running(port):
    # 仅请求空闲服务退出，保留正在作答的窗口。
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/shutdown",
                                     data=b"{}", headers={"X-XXT-Client": "launcher"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            reply = json.loads(resp.read())
        if not reply.get("ok"):
            print(reply.get("error") or "还有任务正在进行，请稍后重试。", flush=True)
            return False
    except (OSError, ValueError):
        return False
    for _ in range(40):
        time.sleep(0.2)
        if not _already_running(port):
            return True
    return False


def _open_ui(port):
    url = f"http://127.0.0.1:{port}/?startup=1"
    if not open_app_window(url):
        import webbrowser
        webbrowser.open(url)


def serve(port: int = DEFAULT_PORT, *, open_window=True, block=True, restart=False) -> int:
    config.ensure_dirs()
    info = _running_info(port)
    if info is not None and info.get("store_id", _STORE_ID) == _STORE_ID:
        idle = not (info.get("busy") or info.get("running") or info.get("homework_open"))
        if (_should_take_over(info) or (restart and idle)) and _stop_running(port):
            info = None
        if info is not None:
            if open_window:
                _open_ui(port)
            return port
    try:
        httpd = LocalServer(("127.0.0.1", port))
    except OSError:
        httpd = LocalServer(("127.0.0.1", 0))
    flow.load()
    actual_port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print(f"界面服务已启动：http://127.0.0.1:{actual_port}/", flush=True)
    if open_window:
        _open_ui(actual_port)
    if not block:
        return actual_port
    try:
        while not httpd.finished.wait(1):
            if open_window and httpd.unattended() and flow.reserve("closing"):
                break
    except KeyboardInterrupt:
        pass
    finally:
        httpd.shutdown()
        httpd.server_close()
    if httpd.pending_cleanup is not None:
        result = cleanup.run(include_optional=httpd.pending_cleanup)
        if result["errors"]:
            print("部分缓存仍被占用，可在下次关闭时再清理。", flush=True)
    return actual_port


if __name__ == "__main__":
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8")
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT,
          open_window=os.environ.get("XXT_NO_WINDOW") != "1")
