"""使用 Node.js 检查脚本文件和页面中的内联脚本。"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
sys.stdout.reconfigure(encoding="utf-8")


def find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    for guess in (r"C:\Program Files\nodejs\node.exe",):
        if Path(guess).exists():
            return guess
    return None


def main() -> int:
    node = find_node()
    if not node:
        print("[SKIP] 未安装 Node.js，已跳过脚本语法检查。")
        return 0
    print("node:", node, flush=True)

    with tempfile.NamedTemporaryFile(prefix="_xxt_check_", suffix=".js", delete=False) as f:
        tmp = Path(f.name)
    ok = True
    checked = 0
    try:
        for js in sorted([*WEB.glob("*.js"), *(ROOT / "src").glob("*.js")]):
            r = subprocess.run([node, "--check", str(js)], capture_output=True, text=True)
            ok = ok and r.returncode == 0
            checked += 1
            print(f"[{'PASS' if r.returncode == 0 else 'FAIL'}] {js.name}")
            if r.returncode:
                print(r.stderr[:800])
        for html in sorted(WEB.glob("*.html")):
            text = html.read_text(encoding="utf-8", errors="replace")
            for i, block in enumerate(re.findall(r"<script>(.*?)</script>", text, re.S), 1):
                tmp.write_text(block, encoding="utf-8")
                r = subprocess.run([node, "--check", str(tmp)],
                                   capture_output=True, text=True)
                good = r.returncode == 0
                ok = ok and good
                checked += 1
                print(f"[{'PASS' if good else 'FAIL'}] {html.name} script#{i} ({len(block)} 字符)")
                if not good:
                    print(r.stderr[:800])
    finally:
        tmp.unlink(missing_ok=True)

    print()
    print(f"已检查 {checked} 个脚本，" + ("全部通过" if ok else "存在语法错误"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
