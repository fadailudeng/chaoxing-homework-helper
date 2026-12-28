"""预览和清理缓存。清理前后都要核对受保护的文件。"""
from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402


@dataclass
class Target:
    """可清理的文件或目录。"""

    path: Path
    why: str
    rebuild: str
    optional: bool = False   # 调试文件需要单独勾选。


def clean_targets() -> list[Target]:
    """列出允许清理的路径及重建方式。"""
    return [
        Target(
            path=config.WEBVIEW_PROFILE_DIR,
            why="助手界面的 Edge 缓存和显示偏好",
            rebuild="下次打开时由 Edge 重建，首次启动可能稍慢",
        ),
        Target(
            path=config.DEBUG_DIR / "preview_profile",
            why="界面预览使用的浏览器目录",
            rebuild="下次预览时自动重建",
        ),
        Target(
            path=config.RAW_HTML_DIR,
            why="调试时保存的课程和作业原始页面",
            rebuild="开启调试后再次同步才会生成",
            optional=True,
        ),
        Target(
            path=config.DEBUG_DIR / "course_list_raw.json",
            why="排查课程缺失时保存的原始列表",
            rebuild="运行 tests/inspect_courses.py 可重新生成",
            optional=True,
        ),
        # debug 下也可能有作业备份，只列出已知的临时文件。
        *[
            Target(
                path=config.DEBUG_DIR / name,
                why="调试截图和预览文件",
                rebuild="需要时可重新生成预览",
                optional=True,
            )
            for name in (
                "ui_preview.png",
                "ui_picker.png",
                "ui_picker_todo.png",
                "ui_blocked.png",
                "verify_page.png",
                "preview.png",
                "preview.html",
            )
        ],
    ]


def _protected() -> list[tuple[Path, str]]:
    """列出账号、作业和程序文件的保护范围。"""
    return [
        (config.BROWSER_PROFILE_DIR, "学习通登录信息"),
        (config.DATA_DIR / "ai_profiles", "聊天网站登录信息"),
        (config.STATE_JSON, "最近一次登录记录"),
        (config.RESULT_JSON, "作业列表"),
        (config.TASKS_JSON, "题目索引"),
        (config.TASKS_DIR, "Markdown 题目文件"),
        (config.COURSES_CACHE, "课程列表缓存"),
        (config.SELECTION_JSON, "选课和同步设置"),
        (config.SCAN_LOG, "同步日志"),
        (config.WEB_DIR, "界面网页"),
        (config.ROOT / "src", "程序代码"),
        (config.ROOT / "assets", "图标等资源"),
    ]


# 备份文件名包含生成时间。
_PROTECTED_GLOBS: tuple[tuple[str, str], ...] = (
    ("debug/homework_backup_*.json", "作业历史备份"),
)


def _glob_protected(path: Path) -> str | None:
    """匹配带时间戳的作业备份。"""
    try:
        rel = path.resolve().relative_to(config.ROOT.resolve()).as_posix()
    except (OSError, ValueError):
        return None
    for pattern, label in _PROTECTED_GLOBS:
        if fnmatch(rel, pattern):
            return label
    return None


def _size_of(path: Path) -> tuple[int, int]:
    """统计占用的字节数和文件数。"""
    if not path.exists():
        return 0, 0
    if path.is_file():
        try:
            return path.stat().st_size, 1
        except OSError:
            return 0, 0
    total = 0
    count = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
                count += 1
            except OSError:
                pass
    return total, count


def _fingerprint() -> dict[str, str]:
    """记录目录是否存在以及文件大小。"""
    out: dict[str, str] = {}
    for path, _label in _protected():
        if not path.exists():
            out[str(path)] = "missing"
        elif path.is_file():
            try:
                out[str(path)] = f"{path.stat().st_size}"
            except OSError:
                out[str(path)] = "unreadable"
        else:
            out[str(path)] = "dir"
    return out


def _mb(n: int) -> float:
    return round(n / 1048576, 1)


def survey(include_optional: bool = False) -> dict:
    """预览清理范围、占用空间和保留项。"""
    items = []
    total = 0
    for t in clean_targets():
        if t.optional and not include_optional:
            continue
        size, count = _size_of(t.path)
        if size == 0 and count == 0 and not t.path.exists():
            continue
        total += size
        items.append({
            "path": str(t.path.relative_to(config.ROOT)),
            "size_mb": _mb(size),
            "files": count,
            "why": t.why,
            "rebuild": t.rebuild,
            "optional": t.optional,
        })
    protected = [
        {
            "path": str(p.relative_to(config.ROOT)) if p.is_relative_to(config.ROOT) else p.name,
            "label": label,
            "exists": p.exists(),
        }
        for p, label in _protected()
    ]
    return {
        "items": items,
        "total_mb": _mb(total),
        "protected": protected,
    }


def _guard(path: Path) -> None:
    """校验实际路径，排除保护目录和它的子目录、父目录。"""
    try:
        target = path.resolve()
    except OSError:
        target = path
    allowed = {t.path.resolve() for t in clean_targets()}
    if target not in allowed or config.ROOT.resolve() not in target.parents:
        raise ValueError(f"{path} 不在清理范围内")
    hit = _glob_protected(path)
    if hit:
        raise ValueError(f"{path} 属于受保护的文件（{hit}）")
    for prot, label in _protected():
        try:
            prot_r = prot.resolve()
        except OSError:
            prot_r = prot
        if target == prot_r or prot_r in target.parents or target in prot_r.parents:
            raise ValueError(f"{path} 与受保护的目录重叠（{label}）")


def run(include_optional: bool = False) -> dict:
    """只清理通过检查的路径，分别返回清理结果和保护项的核对结果。"""
    before_fp = _fingerprint()

    removed: list[dict] = []
    errors: list[str] = []
    freed = 0

    for t in clean_targets():
        if t.optional and not include_optional:
            continue
        try:
            _guard(t.path)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if not t.path.exists():
            continue
        size, count = _size_of(t.path)
        try:
            if t.path.is_file():
                t.path.unlink()
            else:
                shutil.rmtree(t.path, ignore_errors=False)
        except OSError as exc:
            errors.append(f"{t.path.name} 未能清理（{type(exc).__name__}）。"
                          "请关闭助手窗口后重试。")
            continue
        if t.path.exists():
            left, _ = _size_of(t.path)
            errors.append(f"{t.path.name} 仍有 {_mb(left)} MB 未清理。"
                          "请关闭助手窗口后重试。")
            continue
        freed += size
        removed.append({
            "path": str(t.path.relative_to(config.ROOT)),
            "size_mb": _mb(size),
            "files": count,
        })

    after_fp = _fingerprint()
    damaged = [p for p in before_fp if before_fp[p] != after_fp.get(p)]
    if damaged:
        errors.append("清理前后有文件发生变化，请检查 " + "、".join(damaged))

    return {
        "removed": removed,
        "freed_mb": _mb(freed),
        "errors": errors,
        "protected_ok": not damaged,
    }
