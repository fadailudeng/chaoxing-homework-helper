"""在独立的浏览器目录中检查学习通首页和课程接口的连接。"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import browser
import config


def main() -> int:
    targets = (("学习通首页", config.HOME_URL), ("课程列表", config.COURSE_LIST_API + "?view=json&rss=1"))
    failed = False
    with TemporaryDirectory(prefix="_xxt_network_") as tmp:
        with browser.open_context(headless=True, profile_dir=tmp) as ctx:
            for label, url in targets:
                try:
                    response = ctx.request.get(url, timeout=config.REQUEST_TIMEOUT_MS)
                    print(f"{label}  HTTP {response.status}")
                    failed |= response.status >= 500
                except Exception as exc:
                    print(f"{label}  连接失败（{type(exc).__name__}）")
                    failed = True
    print("本次检查使用独立会话。返回登录页或要求登录，都说明服务器有响应。")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
