"""管理程序资源、用户数据路径和同步设置。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

VERSION = "1.0.0"
FROZEN = getattr(sys, "frozen", False)
DEBUG_HTML = os.environ.get("XXT_DEBUG_HTML") == "1"
RESOURCES = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parent.parent


def app_home() -> Path:
    """单文件版默认使用本机用户目录。放在源码旁时复用项目数据。"""
    if os.environ.get("XXT_HOME"):
        return Path(os.environ["XXT_HOME"]).resolve()
    if not FROZEN:
        return RESOURCES
    here = Path(sys.executable).resolve().parent
    if (here / "src" / "config.py").is_file() and (here / "web" / "ui.html").is_file():
        return here
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "XXT-Homework-Helper"


ROOT = app_home()
DATA_DIR = ROOT / "data"
DEBUG_DIR = ROOT / "debug"
WEB_DIR = RESOURCES / "web"
RAW_HTML_DIR = DEBUG_DIR / "raw_html"

# 登录目录和快照均含账号会话信息。
BROWSER_PROFILE_DIR = DATA_DIR / "browser_profile"
STATE_JSON = DATA_DIR / "login_state.json"
LOCK_FILE = DATA_DIR / "app.lock"
RESULT_JSON = DATA_DIR / "homework.json"
COURSES_CACHE = DATA_DIR / "courses_cache.json"
SELECTION_JSON = DATA_DIR / "selection.json"
TASKS_JSON = DATA_DIR / "tasks.json"
TASKS_DIR = DATA_DIR / "题目"
DASHBOARD_HTML = (WEB_DIR if ROOT == RESOURCES else DATA_DIR) / "作业看板.html"
TASK_PAGE_HTML = WEB_DIR / "题目.html"
SCAN_LOG = DATA_DIR / "scan_log.txt"
ASSETS_DIR = RESOURCES / "assets"

# 学习通学生端使用的网页接口。
HOME_URL = "https://i.chaoxing.com/"
COURSE_LIST_API = "https://mooc1-api.chaoxing.com/mycourse/backclazzdata"
COURSE_MIDDLE_URL = "https://mooc1.chaoxing.com/visit/stucoursemiddle"
WORK_LIST_URL = "https://mooc1.chaoxing.com/mooc-ans/mooc2/work/list"
WORK_TASK_URL = "https://mooc1.chaoxing.com/mooc-ans/mooc2/work/task"

# 每档分别设置课程之间和翻页之间的间隔，单位为秒。
SPEED_PRESETS = {
    "gentle": {
        "label": "慢速", "desc": "每门课间隔 2 到 4 秒",
        "course": (2.0, 4.0), "page": (1.0, 2.0),
    },
    "standard": {
        "label": "标准", "desc": "每门课间隔 1 到 2 秒",
        "course": (1.0, 2.0), "page": (0.6, 1.2),
    },
    "fast": {
        "label": "快速", "desc": "每门课间隔 0.5 到 1 秒，可能需要验证",
        "course": (0.5, 1.0), "page": (0.3, 0.6),
    },
}
SPEED = os.environ.get("XXT_SPEED", "standard")
COURSE_DELAY_SEC = SPEED_PRESETS["standard"]["course"]
PAGE_DELAY_SEC = SPEED_PRESETS["standard"]["page"]
CONCURRENCY = int(os.environ.get("XXT_CONCURRENCY", "1"))
# 没有分页栏时，满页后再读一次。
PAGE_SIZE_GUESS = int(os.environ.get("XXT_PAGE_SIZE", "12"))
MAX_PAGES = 10
REQUEST_TIMEOUT_MS = 15000
RETRY = 2
MAX_COURSES = int(os.environ.get("XXT_MAX_COURSES", "150"))
# 部分正在上课的班级也有 isretire 标记，默认保留。
SKIP_RETIRED = os.environ.get("XXT_SKIP_RETIRED", "0") == "1"

BROWSER_CHANNEL = os.environ.get("XXT_BROWSER", "msedge")
HEADLESS_SCAN = os.environ.get("XXT_HEADLESS", "0") == "1"

# 看板窗口和学习通登录窗口分别使用独立的浏览器目录。
UI_HTML = WEB_DIR / "ui.html"
WEBVIEW_PROFILE_DIR = DATA_DIR / "ui_profile"
EDGE_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)


def find_edge() -> str | None:
    for path in EDGE_CANDIDATES:
        if Path(path).exists():
            return path
    return None


def speed_preset(name: str | None = None) -> tuple[tuple[float, float], tuple[float, float]]:
    """返回课程之间和翻页之间的等待范围，单位为秒。"""
    preset = SPEED_PRESETS.get(name or SPEED) or SPEED_PRESETS["standard"]
    return tuple(preset["course"]), tuple(preset["page"])


def ensure_dirs() -> None:
    for d in (DATA_DIR, DEBUG_DIR, RAW_HTML_DIR, BROWSER_PROFILE_DIR):
        d.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, data, *, indent: int | None = 2) -> None:
    """先在同一目录写完临时文件，再替换旧文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix="_xxt-", delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=indent), encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
