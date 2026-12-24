"""解析学习通作业列表的状态、剩余时间和分页信息。"""
from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

TODO = "todo"
PEER = "peer"
GRADING = "grading"
DONE = "done"
UNKNOWN = "unknown"

STATE_TEXT = {
    TODO: "未交",
    PEER: "待互评",
    GRADING: "待批阅",
    DONE: "已完成",
    UNKNOWN: "未知",
}
PENDING_STATES = (TODO, PEER)
# 先匹配明确的完成状态。
_STATUS_RULES = (
    (DONE, re.compile(r"已完成|已批改|已批閱|已批阅|已互評|已互评|已提交|已交卷")),
    (PEER, re.compile(r"待互評|待互评")),
    (GRADING, re.compile(r"待批閱|待批阅|待批改|待評分|待评分|待評閱|待评阅")),
    (TODO, re.compile(r"未交|未提交|未完成")),
)

_REMAIN_RE = re.compile(r"剩余\s*(?:(\d+)\s*天)?\s*(?:(\d+)\s*小时)?\s*(?:(\d+)\s*分钟)?\s*(?:(\d+)\s*秒)?")
_CLOSED_RE = re.compile(r"已结束|已截止|已过期|已停止")


def classify_status(text: str | None) -> str:
    """将不同版本的状态文案归入同一分类。"""
    t = (text or "").strip()
    if not t:
        return UNKNOWN
    for state, pattern in _STATUS_RULES:
        if pattern.search(t):
            return state
    return UNKNOWN


def parse_remain_hours(text: str | None) -> float | None:
    """将倒计时换算为小时，缺少时间时返回 None。"""
    t = (text or "").strip()
    if not t:
        return None
    if _CLOSED_RE.search(t):
        return 0.0
    m = _REMAIN_RE.search(t)
    if not m or not any(m.groups()):
        return None
    days = int(m.group(1) or 0)
    hours = int(m.group(2) or 0)
    mins = int(m.group(3) or 0)
    secs = int(m.group(4) or 0)
    hours_left = days * 24 + hours + mins / 60 + secs / 3600
    return round(hours_left, 6 if secs else 2)


def _query_param(url: str, key: str) -> str | None:
    m = re.search(rf"[?&]{re.escape(key)}=([0-9]+)", url or "")
    return m.group(1) if m else None


_VERIFY_SIGNS = (
    "请输入图片中的验证码",
    "processVerifyPng",
    "yzmTips",
    "【9010】",
)


def looks_like_verify_page(html: str) -> bool:
    """识别需要手动验证的页面。"""
    head = (html or "")[:20000]
    return any(sign in head for sign in _VERIFY_SIGNS)


def looks_like_login_page(html: str) -> bool:
    """识别会话过期后返回的登录页。"""
    if not html or len(html) < 200:
        return True
    head = html[:8000]
    if "passport2.chaoxing.com" in head or "passport.chaoxing.com" in head:
        return True
    if re.search(r"请\s*登\s*录|用户登录|账号登录", head):
        return True
    return False


def parse_total_pages(html: str) -> int:
    """从分页栏读取末页页码，缺少分页栏时返回 1。"""
    soup = BeautifulSoup(html or "", "lxml")
    page = soup.select_one("#page")
    if page is None:
        return 1
    pages: list[int] = []
    for li in page.find_all("li"):
        classes = " ".join(li.get("class") or [])
        if "xl-prevPage" in classes or "xl-nextPage" in classes:
            continue
        text = li.get_text(strip=True)
        if text.isdigit():
            pages.append(int(text))
    return max(pages) if pages else 1


def _parse_item(li: Any) -> dict[str, Any] | None:
    title_el = li.select_one(".overHidden2") or li.select_one(".right-content p")
    if title_el is None:
        return None

    title = (title_el.get("title") or title_el.get_text(strip=True) or "").strip()

    status_el = li.select_one(".status")
    status_raw = status_el.get_text(strip=True) if status_el else ""
    state = classify_status(status_raw)

    time_el = li.select_one(".time")
    remain_text = ""
    if time_el is not None:
        remain_text = time_el.get_text(" ", strip=True)

    # 不限时的作业也可能没有 .time。只有明确的截止标记或倒计时归零才判过期。
    remaining = parse_remain_hours(remain_text)
    if _CLOSED_RE.search(remain_text + status_raw):
        is_expired, end_unknown = True, False
    elif time_el is None:
        is_expired = False
        end_unknown = True
    else:
        is_expired = "notOver" not in (time_el.get("class") or []) and remaining == 0
        end_unknown = remaining is None

    tag_classes: set[str] = set()
    for tag in li.select(".tag"):
        tag_classes.update(tag.get("class") or [])
    label_text = " ".join(el.get_text(strip=True) for el in li.select(".label"))
    is_peer = ("icon-hp-gy" in tag_classes) or ("互评" in label_text) or (state == PEER)

    url = (li.get("data") or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    elif url.startswith("/"):
        url = "https://mooc1.chaoxing.com" + url

    return {
        "title": title,
        "status_raw": status_raw,
        "state": state,
        "state_text": STATE_TEXT[state],
        "is_peer": is_peer,
        "is_expired": bool(is_expired),
        "end_unknown": bool(end_unknown),
        "remain_text": remain_text,
        "remain_hours": remaining,
        "url": url,
        "work_id": _query_param(url, "workId"),
        "answer_id": _query_param(url, "answerId"),
    }


def parse_homework_list(html: str) -> list[dict[str, Any]]:
    """读取单页作业，不附加课程信息。"""
    soup = BeautifulSoup(html or "", "lxml")
    items: list[dict[str, Any]] = []
    for li in soup.find_all("li"):
        if not li.get("data"):
            continue
        item = _parse_item(li)
        if item is not None:
            items.append(item)
    return items


def summarize(items: list[dict[str, Any]]) -> dict[str, int]:
    """按状态汇总作业数量。"""
    stats = {state: 0 for state in STATE_TEXT}
    for it in items:
        stats[it["state"]] = stats.get(it["state"], 0) + 1
    stats["pending"] = sum(1 for it in items
                           if it["state"] in PENDING_STATES and not it.get("is_expired"))
    stats["total"] = len(items)
    return stats
