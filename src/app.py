"""启动桌面窗口或执行离线自检。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
import server  # noqa: E402


def _redirect_output() -> None:
    """pythonw 和单文件版没有控制台，启动日志写到 data/app.log。"""
    if not config.FROZEN and sys.stdout is not None and sys.stderr is not None:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        return
    try:
        config.ensure_dirs()
        handle = open(config.DATA_DIR / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = handle
        sys.stderr = handle
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    _redirect_output()
    try:
        if "--check-package" in sys.argv:
            # 用内置样例检查打包资源和浏览器。
            from playwright.sync_api import sync_playwright
            from tempfile import TemporaryDirectory
            import parser as hwparser
            import report
            for name, _ in server._FILES.values():
                if not (config.WEB_DIR / name).is_file():
                    raise RuntimeError(f"缺少界面资源 {name}")
            filler = (config.RESOURCES / "src" / "fill_page.js").read_text("utf-8")
            if not hwparser.parse_homework_list('<li data="/"><p class="overHidden2">离线检查</p></li>'):
                raise RuntimeError("作业解析失败")
            with sync_playwright() as pw:
                edge = pw.chromium.launch(channel=config.BROWSER_CHANNEL, headless=True, chromium_sandbox=True)
                try:
                    with TemporaryDirectory(prefix="_xxt_check_") as tmp:
                        board = report.render({"courses": []}, Path(tmp) / "离线看板.html")
                        page = edge.new_page(offline=True)
                        page.goto(board.as_uri())
                        if page.evaluate(filler, {"url": page.url, "entries": [], "ids": {}}) != []:
                            raise RuntimeError("草稿功能检查失败")
                        page.get_by_text("没有待办作业", exact=True).wait_for(timeout=8000)
                finally:
                    edge.close()
            print(f"学习通作业助手 {config.VERSION} 离线检查通过。", flush=True)
            return 0
        server.serve(int(os.environ.get("XXT_PORT", server.DEFAULT_PORT)),
                     open_window=os.environ.get("XXT_NO_WINDOW") != "1",
                     restart="--restart" in sys.argv)
    except Exception as exc:  # noqa: BLE001
        try:
            print(f"启动失败：{type(exc).__name__}: {exc}", flush=True)
        except Exception:  # noqa: BLE001
            pass
        # 启动失败时仍可打开上次保存的看板。
        try:
            if "--check-package" in sys.argv or os.environ.get("XXT_NO_WINDOW") == "1":
                return 1
            if config.DASHBOARD_HTML.exists():
                os.startfile(str(config.DASHBOARD_HTML))  # noqa: S606
            else:
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    0, f"无法启动，请检查 Microsoft Edge 和本地文件权限。\n日志位置：{config.DATA_DIR / 'app.log'}",
                    "学习通作业助手", 0x10)
        except Exception:  # noqa: BLE001
            pass
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
