"""在命令行登录、同步或打开最近保存的看板。"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import config
import report
import scanner
import xxt_jobs as jobs


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="省略命令时，自动同步并打开离线看板。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "command", nargs="?", default="run",
        choices=("run", "login", "check", "scan", "dashboard", "unblock"),
        help="run 同步并打开看板，login 登录，check 检查登录，scan 只同步，"
             "dashboard 打开上次的看板，unblock 在学习通完成验证",
    )
    parser.add_argument("--max-courses", type=int, metavar="N", help="本次最多同步 N 门课")
    parser.add_argument("--skip-retired", action="store_true", help="跳过标记为已归档的课程")
    parser.add_argument("--headless", action="store_true", help="同步时只使用已有登录，过期时退出")
    args = parser.parse_args(argv)
    if args.max_courses is not None and args.max_courses < 1:
        parser.error("--max-courses 至少为 1")
    return args


def open_board(path: Path) -> int:
    if not path.is_file():
        print("还没有看板，请先同步作业。")
        return 1
    try:
        os.startfile(str(path))
    except OSError:
        print(f"请在浏览器中打开 {path}")
        return 1
    return 0


def run(args: argparse.Namespace) -> int:
    if args.command == "dashboard":
        return open_board(config.DASHBOARD_HTML)
    if args.command == "unblock":
        print("请在学习通窗口完成验证，完成后窗口会自动关闭。", flush=True)
        jobs.verify_in_browser()
        status = jobs.unblock_snapshot()
        print(status["message"])
        return 0 if status["phase"] == "done" else 1

    interactive = args.command == "login" or (args.command != "check" and not args.headless)
    if interactive:
        print("正在连接学习通。如果出现登录窗口，请在窗口中登录。", flush=True)
    with jobs.session(interactive=interactive) as (ctx, courses):
        if args.command in ("login", "check"):
            print(f"已登录，共 {len(courses)} 门课。")
            return 0
        result = scanner.scan_all(
            ctx, courses=courses, max_courses=args.max_courses, skip_retired=args.skip_retired,
        )

    saved = scanner.save(result, enrolled=courses)
    path = report.render(saved)
    summary = saved["summary"]
    print(f"已同步 {summary['courses_scanned']} 门课。看板上还有 {summary['pending']} 份待办。")
    print(f"离线看板已保存到 {path}")
    if saved.get("aborted_reason"):
        print("学习通需要验证。运行「手动过验证码.bat」完成验证后，请重新同步。")
    if args.command == "run":
        return open_board(path)
    return 0


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    try:
        return run(args)
    except KeyboardInterrupt:
        print("\n已停止。")
        return 130
    except scanner.LoginRequired:
        print("请运行「登录学习通.bat」登录，再同步作业。")
        return 2
    except scanner.VerificationRequired:
        print("请运行「手动过验证码.bat」，在学习通窗口完成验证。")
        return 2
    except RuntimeError as exc:
        print(exc)
        return 3
    except OSError:
        print("无法读写本地文件，请检查目录权限和剩余空间。")
        return 1
    except Exception as exc:
        print(f"未能完成操作（{type(exc).__name__}）。请检查网络，稍后再试。")
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
