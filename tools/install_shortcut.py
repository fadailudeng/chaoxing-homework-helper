"""为项目目录里的单文件版或源码创建 Windows 桌面快捷方式。"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "assets" / "app.ico"
APP = ROOT / "src" / "app.py"

SCRIPT = """
$ErrorActionPreference = 'Stop'
$desktop = [Environment]::GetFolderPath('Desktop')
$path = Join-Path $desktop ($env:XXT_LINK_NAME + '.lnk')
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($path)
$link.TargetPath = $env:XXT_LINK_TARGET
$link.Arguments = [string]$env:XXT_LINK_ARGS
$link.WorkingDirectory = $env:XXT_LINK_ROOT
$link.IconLocation = $env:XXT_LINK_ICON
$link.Description = $env:XXT_LINK_LABEL
$link.Save()
if (-not (Test-Path -LiteralPath $path)) { exit 1 }
"""


def shortcut_target() -> tuple[Path, str]:
    for name in ("学习通作业助手.exe", "XXT-Homework-Helper.exe"):
        exe = ROOT / name
        if exe.is_file():
            return exe, ""
    if not APP.is_file():
        raise FileNotFoundError(APP)
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    return (pythonw if pythonw.is_file() else Path(sys.executable)), f'"{APP}"'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="学习通作业助手", help="桌面图标名称")
    name = parser.parse_args().name.strip()
    if not name or any(c in name for c in '\\/:*?"<>|\r\n'):
        parser.error("请使用有效的快捷方式名称。")
    target, args = shortcut_target()
    env = dict(os.environ, XXT_LINK_NAME=name, XXT_LINK_TARGET=str(target),
               XXT_LINK_ROOT=str(ROOT), XXT_LINK_ARGS=args,
               XXT_LINK_LABEL="查看作业、互评和截止时间",
               XXT_LINK_ICON=str(ICON if ICON.is_file() else target))
    proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SCRIPT], env=env)
    if not proc.returncode:
        print(f"已在桌面创建「{name}」。")
    return proc.returncode


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
