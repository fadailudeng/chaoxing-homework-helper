"""检查课程列表结构，默认只输出数量和归档标记分布。"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import browser
import config
import scanner


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", action="store_true", help="将含个人信息的原始响应保存到本机 debug 目录")
    args = parser.parse_args()
    with browser.single_instance(), browser.open_context(headless=True) as ctx:
        response = ctx.request.get(
            f"{config.COURSE_LIST_API}?view=json&rss=1",
            timeout=config.REQUEST_TIMEOUT_MS, headers=scanner.init_headers(ctx),
        )
        if response.status != 200:
            print(f"课程列表暂时无法读取（HTTP {response.status}）。")
            return 1
        try:
            data = response.json()
        except ValueError:
            data = {}
        if not isinstance(data, dict) or data.get("result") != 1:
            print("请先在助手里登录学习通。")
            return 2

    channels = data.get("channelList") or []
    contents = [ch.get("content") or {} for ch in channels]
    counts = [len((c.get("course") or {}).get("data") or []) for c in contents]
    flags = Counter(str(c.get("isretire")) for c in contents)
    print(f"共 {len(channels)} 个分组，含多门课程的分组有 {sum(n > 1 for n in counts)} 个。")
    print(f"归档标记分布  {dict(flags)}")
    if args.save:
        path = config.DEBUG_DIR / "course_list_raw.json"
        config.write_json(path, data)
        print(f"原始课程记录已保存到 {path}，请勿分享。")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
