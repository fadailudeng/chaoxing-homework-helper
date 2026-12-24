"""在命令行预览或清理缓存。默认只预览，加 --optional 时包含调试文件。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

import cleanup  # noqa: E402


def _print_survey(include_optional: bool) -> dict:
    info = cleanup.survey(include_optional=include_optional)
    if not info["items"]:
        print("        没有可清理的缓存。")
    for it in info["items"]:
        print(f"        {it['size_mb']:>8.1f} MB  {it['files']:>5} 个文件  {it['path']}")
    print(f"        {'-' * 46}")
    print(f"        {info['total_mb']:>8.1f} MB  合计")
    return info


def _print_protected() -> None:
    print("        保留以下文件和目录")
    for item in cleanup.survey()["protected"]:
        mark = "ok " if item["exists"] else "-- "
        print(f"          [{mark}] {item['path']}  ({item['label']})")


def main(argv: list[str]) -> int:
    action = argv[1] if len(argv) > 1 else "survey"
    include_optional = "--optional" in argv

    if action == "survey":
        _print_survey(include_optional)
        _print_protected()
        return 0

    if action == "run":
        import server
        if server._running_info(server.DEFAULT_PORT):
            print("助手仍在运行。请先退出，或在设置里选择「退出时清理」。")
            return 1
        _print_survey(include_optional)
        result = cleanup.run(include_optional=include_optional)
        print(f"        已释放 {result['freed_mb']} MB")
        for err in result["errors"]:
            print(f"        ! {err}")
        if not result["protected_ok"]:
            print("        受保护的文件有变化，请检查上面的提示。")
            return 1
        if result["errors"]:
            return 1
        _print_protected()
        return 0
    if action == "protected":
        _print_protected()
        return 0

    print(f"不支持的操作 {action}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
