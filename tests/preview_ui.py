"""使用临时目录和模拟课程为桌面界面截图。"""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.stdout.reconfigure(encoding="utf-8")


def preview_data():
    from preview_dashboard import preview_data as sample
    return sample()


def main():
    with TemporaryDirectory(prefix="_xxt_preview_") as temp:
        os.environ["XXT_HOME"] = temp
        import server
        from playwright.sync_api import sync_playwright
        port = server.serve(0, open_window=False, block=False)
        address = f"http://127.0.0.1:{port}"
        out = ROOT / "debug"
        out.mkdir(exist_ok=True)
        data = preview_data()
        with sync_playwright() as p:
            edge = p.chromium.launch(channel="msedge", headless=True)
            page = edge.new_page(viewport={"width":1080,"height":795})
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(
                address + "/") else route.abort())
            page.on("pageerror", lambda exc: print("error", exc))
            page.on("console", lambda m: print(m.type, m.text) if m.type=="error" else None)
            page.goto(address, wait_until="domcontentloaded")
            page.locator("#begin").wait_for(timeout=5000)
            page.screenshot(path=out/"_welcome.png")
            server._set(data=data)
            page.reload()
            page.locator(".item").first.wait_for(timeout=5000)
            for width, height, fn in [(1080,795,"ui_preview.png"),(390,844,"_mobile.png"),(830,680,"_small.png")]:
                page.set_viewport_size({"width":width,"height":height})
                page.screenshot(path=out/fn,full_page=True)
            edge.close()
    print("预览已生成", out)


if __name__ == "__main__":
    main()
