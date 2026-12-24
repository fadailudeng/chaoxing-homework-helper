"""检查 Windows 桌面入口、Edge 参数和窗口关闭后的退出行为。"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from pathlib import Path
from queue import Queue
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def check(root: Path) -> None:
    os.environ.update(XXT_HOME=str(root), XXT_PORT="0", XXT_NO_WINDOW="0")
    import app
    import config
    import server

    commands = Queue()
    exit_codes = Queue()

    def start():
        exit_codes.put(app.main())

    # 截取应用窗口的启动参数，用测试自己的浏览器访问同一个地址。
    with patch.object(server, "subprocess") as launcher, patch("webbrowser.open", return_value=False):
        launcher.Popen.side_effect = lambda args, **kw: commands.put(args)
        worker = threading.Thread(target=start, daemon=True)
        worker.start()
        args = commands.get(timeout=10)
        url = next(arg.removeprefix("--app=") for arg in args if arg.startswith("--app="))
        parsed = urlsplit(url)
        assert parsed.hostname == "127.0.0.1" and parsed.query == "startup=1"
        assert args[0] == config.find_edge()
        assert f"--user-data-dir={config.WEBVIEW_PROFILE_DIR}" in args

    try:
        with sync_playwright() as pw:
            edge = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = edge.new_page()
                origin = f"http://127.0.0.1:{parsed.port}/"
                page.route("**/*", lambda route: route.continue_()
                           if route.request.url.startswith(origin) else route.abort())
                page.goto(url)
                page.locator("#begin").wait_for(timeout=8000)
                assert not config.STATE_JSON.exists()
                page.goto("about:blank")
            finally:
                edge.close()
        worker.join(timeout=16)
        assert not worker.is_alive(), "关闭测试页面后，本地服务没有退出。"
        assert exit_codes.get(timeout=1) == 0
        print("PASS 桌面启动参数、首次打开和关闭后退出。")
    finally:
        if worker.is_alive():
            info = server._running_info(parsed.port)
            if info and info.get("store_id") == server._STORE_ID:
                server._stop_running(parsed.port)
            worker.join(timeout=5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="_xxt_desktop_") as tmp:
        check(Path(tmp))
