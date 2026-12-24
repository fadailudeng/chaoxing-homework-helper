"""把看板、样式和本次作业保存成一个可离线打开的网页。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import config


TEMPLATE = "界面预览（假数据）.html"
DATA_START = '<script type="application/json" id="snapshot">'
DATA_END = "</script>"
ITEM_FIELDS = ("title", "state", "is_expired", "remain_hours", "observed_at", "url")
COURSE_FIELDS = ("name", "teacher", "updated_at", "cached_at", "from_cache")


def snapshot_data(result: dict[str, Any]) -> dict[str, Any]:
    """仅保留展示所需字段。个人作业链接仍需留在本机。"""
    courses = []
    for source in result.get("courses") or []:
        course = {key: source[key] for key in COURSE_FIELDS if key in source}
        course["error"] = bool(source.get("error"))
        course["homeworks"] = [
            {key: item[key] for key in ITEM_FIELDS if key in item}
            for item in source.get("homeworks") or []
        ]
        courses.append(course)
    return {
        "scanned_at": result.get("scanned_at"),
        "incomplete": bool(result.get("cancelled") or result.get("aborted_reason")),
        "courses": courses,
    }


def render(result: dict[str, Any], out_path: Path | None = None) -> Path:
    """用本次数据替换示例，最后写入页面，避免题目文本参与模板替换。"""
    template = (config.WEB_DIR / TEMPLATE).read_text("utf-8")
    before, marker, rest = template.partition(DATA_START)
    _, end, after = rest.partition(DATA_END)
    if not marker or not end:
        raise ValueError("离线看板模板缺少作业数据区。")
    css = (config.WEB_DIR / "app.css").read_text("utf-8")
    before = before.replace('<link rel="stylesheet" href="app.css">', f"<style>{css}</style>")
    for name in ("common.js", "board.js"):
        script = (config.WEB_DIR / name).read_text("utf-8")
        after = after.replace(f'<script src="{name}"></script>', f"<script>{script}</script>")
    payload = json.dumps(snapshot_data(result), ensure_ascii=False, allow_nan=False)
    payload = payload.replace("<", r"\u003c")
    path = out_path or config.DASHBOARD_HTML
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(before + marker + payload + end + after, encoding="utf-8")
    return path
