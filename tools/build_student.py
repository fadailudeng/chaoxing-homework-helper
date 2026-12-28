"""只将运行所需的页面、图标和依赖打入 Windows 单文件版。"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from importlib import metadata
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from config import VERSION

WEB = ("ui.html", "题目.html", "app.css", "common.js", "board.js",
       "desktop.js", "questions.js", "drafts.js", "界面预览（假数据）.html")
ASSETS = ("app_icon.png", "app.ico")
NAME = "学习通作业助手"


def version_file(folder):
    """在 Windows 文件属性中显示应用名称和发布版本。"""
    parts = tuple(map(int, VERSION.split("."))) + (0,)
    props = {
        "FileDescription": NAME,
        "FileVersion": VERSION,
        "OriginalFilename": "XXT-Homework-Helper.exe",
        "ProductName": NAME,
        "ProductVersion": VERSION,
    }
    strings = ",\n".join(f"StringStruct({k!r}, {v!r})" for k, v in props.items())
    output = folder / "version.txt"
    output.write_text(
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={parts}, prodvers={parts}, "
        "mask=0x3f, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)), "
        f"kids=[StringFileInfo([StringTable('080404b0', [{strings}])]), "
        "VarFileInfo([VarStruct('Translation', [2052, 1200])])])", encoding="utf-8"
    )
    return output


def notices(folder):
    output = folder / "THIRD_PARTY.txt"
    text = [(ROOT / "LICENSE").read_text("utf-8")]
    for name in ("beautifulsoup4", "soupsieve", "lxml", "playwright", "greenlet", "pyee", "typing_extensions"):
        package = metadata.distribution(name)
        text.append(f"{name} {package.version}")
        for item in package.files or []:
            if ("license" in item.name.lower() or "notice" in item.name.lower()) and (
                ".dist-info/" in str(item) or "driver/package/" in str(item)):
                text.append(package.locate_file(item).read_text("utf-8", errors="replace"))
    output.write_text("\n\n".join(text), encoding="utf-8")
    return output


def main():
    parser = argparse.ArgumentParser(description="构建单文件学生版（不包含个人数据）")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--check", action="store_true", help="构建后用临时目录验证 Edge 和作业解析")
    args = parser.parse_args()
    dest = args.output.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        raise SystemExit("请在 Windows 上构建")
    with TemporaryDirectory(prefix="_xxt_build_") as tmp:
        work = Path(tmp)
        cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
               "--noupx", "--name", NAME, "--icon", str(ROOT / "assets" / "app.ico"),
               "--version-file", str(version_file(work)),
               "--distpath", str(dest), "--workpath", str(work / "build"), "--specpath", str(work),
               "--paths", str(ROOT / "src"), "--hidden-import", "lxml.etree",
               "--hidden-import", "lxml._elementpath", "--exclude-module", "tkinter",
               "--exclude-module", "numpy", "--exclude-module", "PIL"]
        for folder, files in (("web", WEB), ("assets", ASSETS), ("src", ("fill_page.js",))):
            for filename in files:
                cmd.extend(("--add-data", f"{ROOT / folder / filename}{os.pathsep}{folder}"))
        cmd.extend(("--add-data", f"{notices(work)}{os.pathsep}.", str(ROOT / "src" / "app.py")))
        subprocess.run(cmd, cwd=ROOT, check=True)
        exe = dest / f"{NAME}.exe"
        if args.check:
            env = dict(os.environ, XXT_HOME=str(work / "check"), XXT_NO_WINDOW="1")
            test = subprocess.run([str(exe), "--check-package"], cwd=dest, env=env, timeout=120)
            log = work / "check" / "data" / "app.log"
            if log.exists():
                print(log.read_text("utf-8"))
            test.check_returncode()
        print(f"已生成 {exe}  ({exe.stat().st_size / 1048576:.1f} MB)")


if __name__ == "__main__":
    main()
