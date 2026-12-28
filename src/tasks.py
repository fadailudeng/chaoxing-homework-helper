"""按作业读取题目，保存结构化数据和 Markdown 文件。"""
from __future__ import annotations

import json
import random
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import config
import scanner
import task_parser


def _log(msg: str) -> None:
    scanner._log(msg)


def _dump(name: str, text: str) -> None:
    scanner._dump(name, text)


def _pause(bounds: tuple[float, float]) -> None:
    """按选定的速度控制两份作业之间的间隔。"""
    lo, hi = bounds
    time.sleep(random.uniform(lo, hi))


def is_homework_url(url: str) -> bool:
    """学习通通过 task 进入作业，再跳转到同一站点的 dowork 作答页。"""
    if not isinstance(url, str) or url != url.strip() or any(c in url for c in "\\\r\n\t"):
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    expected = urlsplit(config.WORK_TASK_URL)
    answer_path = expected.path.removesuffix("/task") + "/dowork"
    return (parsed.scheme == expected.scheme and parsed.netloc.lower() == expected.netloc
            and parsed.path in (expected.path, answer_path))


def task_key(item: dict) -> tuple[str, str]:
    return str(item.get("course_id") or ""), str(item.get("work_id") or item.get("url") or "")


def due_at(item: dict, stamp: str | None) -> float:
    if item.get("remain_hours") is None:
        return float("inf")
    try:
        return datetime.fromisoformat(item.get("observed_at") or stamp).timestamp() + float(
            item["remain_hours"]) * 3600
    except (TypeError, ValueError, OverflowError):
        return float("inf")


def collect_targets(
    result: dict[str, Any] | None,
    *,
    include_expired: bool = False,
    include_done: bool = False,
    course_ids: list[str] | None = None,
    work_ids: list[str] | None = None,
    max_items: int | None = None,
) -> list[dict[str, Any]]:
    """筛选可读的作业链接，去重后按截止时间排序。"""
    if not result:
        return []

    wanted_courses = {str(x) for x in course_ids} if course_ids else None
    wanted_works = {str(x) for x in work_ids} if work_ids else None

    targets: list[dict[str, Any]] = []
    seen: set[str] = set()

    for course in result.get("courses") or []:
        cid = str(course.get("course_id") or "")
        if wanted_courses and cid not in wanted_courses:
            continue
        for hw in course.get("homeworks") or []:
            state = hw.get("state")
            if state not in ("todo", "peer"):
                if not (include_done and state == "done"):
                    continue
            if hw.get("is_expired") and not include_expired:
                continue
            wid = str(hw.get("work_id") or "")
            if wanted_works and wid not in wanted_works:
                continue
            url = (hw.get("url") or "").strip()
            if not is_homework_url(url):
                continue
            if url in seen:
                continue
            seen.add(url)
            targets.append({
                "course_id": cid,
                "course_name": course.get("name") or "未命名课程",
                "from_cache": bool(course.get("from_cache")),
                "work_id": wid,
                "answer_id": str(hw.get("answer_id") or ""),
                "title": hw.get("title") or "未命名作业",
                "state": state,
                "state_text": hw.get("state_text") or "",
                "remain_text": hw.get("remain_text") or "",
                "remain_hours": hw.get("remain_hours"),
                "observed_at": hw.get("observed_at") or course.get("updated_at")
                               or course.get("cached_at") or result.get("scanned_at"),
                "is_expired": bool(hw.get("is_expired")),
                "url": url,
            })

    # 使用每份作业各自的记录时间，避免旧课程的倒计时被重置。
    now = time.time()
    def priority(t):
        deadline = due_at(t, None)
        return (t["is_expired"], deadline <= now, deadline)
    targets.sort(key=priority)
    if max_items:
        targets = targets[:max_items]
    return targets


def count_candidates(result: dict[str, Any] | None) -> dict[str, int]:
    """统计待办和已过期的作业数量。"""
    if not result:
        return {"pending": 0, "expired": 0, "total": 0}
    available = collect_targets(result, include_expired=True)
    return {"pending": len(available), "expired": sum(t["is_expired"] for t in available),
            "total": len(available)}


def fetch_one(ctx, target: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """读取并解析一份作业，返回题目和错误信息。"""
    if not is_homework_url(target.get("url")):
        return None, "作业地址无效，请先同步作业"
    try:
        resp = ctx.request.get(
            target["url"],
            timeout=config.REQUEST_TIMEOUT_MS,
            headers=scanner.init_headers(ctx),
        )
        html = resp.text()
    except Exception:  # noqa: BLE001
        return None, "读取失败，请检查网络后重试"

    _dump(f"task_{target['work_id'] or 'unknown'}", html)

    if task_parser.looks_like_verify_page(html):
        raise scanner.VerificationRequired("请在学习通窗口完成图片验证。")
    scanner.check_response(resp.status)
    if task_parser.looks_like_login_page(html):
        raise scanner.LoginRequired(f"查看《{target['title']}》需要重新登录。")

    parsed = task_parser.parse_task_page(html)
    if not parsed["ok"]:
        note = "。".join(parsed["warnings"]) or "没有读到题目"
        return parsed, note
    return parsed, None


def fetch_all(
    ctx,
    targets: list[dict[str, Any]],
    *,
    speed: str | None = None,
    on_progress=None,
) -> dict[str, Any]:
    """逐份读取作业，保留已完成的结果。"""
    course_delay, _page_delay = config.speed_preset(speed)
    _log(f"准备读取 {len(targets)} 份作业的题目。")

    started = time.time()
    tasks: list[dict[str, Any]] = []
    aborted: str | None = None

    for idx, target in enumerate(targets, 1):
        t0 = time.time()
        try:
            parsed, err = fetch_one(ctx, target)
        except scanner.VerificationRequired as exc:
            aborted = str(exc)
            _log(f"第 {idx}/{len(targets)} 份作业需要验证。{exc}")
            break
        except (scanner.LoginRequired, scanner.AccessPaused):
            raise
        except Exception as exc:  # noqa: BLE001
            parsed, err = None, f"读取失败（{type(exc).__name__}）"

        stats = (parsed or {}).get("summary") or task_parser.summarize([])
        item = {
            **{k: target[k] for k in (
                "course_id", "course_name", "from_cache", "work_id", "answer_id",
                "title", "state", "state_text", "remain_text", "remain_hours",
                "is_expired", "url",
            )},
            "observed_at": target.get("observed_at"),
            "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "ok": bool(parsed and parsed["ok"]),
            "error": err,
            "page_title": (parsed or {}).get("page_title", ""),
            "questions": (parsed or {}).get("questions", []),
            "summary": stats,
            "fallback_text": (parsed or {}).get("fallback_text", ""),
            "requirement": (parsed or {}).get("requirement", ""),
            "warnings": (parsed or {}).get("warnings", []),
            "cost_sec": round(time.time() - t0, 1),
        }
        tasks.append(item)

        flag = "OK " if item["ok"] else "ERR"
        _log(
            f"{flag} [{idx}/{len(targets)}] {item['course_name']} · {item['title']}"
            f"  题目 {stats.get('total', 0)} 道"
            + (f"  总分 {stats['score']}" if stats.get("score") else "")
            + (f"  {err}" if err else "")
        )
        if on_progress:
            try:
                on_progress(idx, len(targets), item, stats, err)
            except Exception:  # noqa: BLE001
                pass
        if idx < len(targets):
            _pause(course_delay)

    overall = {
        "fetched": len(tasks),
        "ok": sum(1 for t in tasks if t["ok"]),
        "failed": sum(1 for t in tasks if not t["ok"]),
        "questions": sum(t["summary"].get("total", 0) for t in tasks),
        "elapsed_sec": round(time.time() - started, 1),
    }
    _log(f"已读取 {overall['fetched']} 份（成功 {overall['ok']}、失败 {overall['failed']}），"
         f"共 {overall['questions']} 道题，耗时 {overall['elapsed_sec']} 秒")

    result: dict[str, Any] = {
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "tasks": tasks,
        "summary": overall,
    }
    if aborted:
        result["aborted_reason"] = aborted
    return result


def merge_tasks(result: dict, previous: dict | None, homework: dict | None) -> dict:
    """更新本次读取的题目，只保留仍出现在作业列表中的旧记录。"""
    existing = {task_key(t): t for t in (previous or {}).get("tasks", [])}
    allowed = {(str(c.get("course_id")), str(h.get("work_id") or h.get("url")))
               for c in (homework or {}).get("courses", []) for h in c.get("homeworks", [])}
    merged = []
    for item in result["tasks"]:
        old = existing.pop(task_key(item), None)
        if old and old.get("ok") and not item.get("ok") and not item.get("requirement"):
            item = dict(old, from_cache=True, error="这次没能更新，显示的是上次保存的题目。")
        merged.append(item)
    merged.extend(t for k, t in existing.items() if k in allowed)
    return dict(result, tasks=merged, summary={
        "fetched": len(merged),
        "ok": sum(bool(t.get("ok")) for t in merged),
        "failed": sum(not t.get("ok") for t in merged),
        "questions": sum(len(t.get("questions") or []) for t in merged),
        "elapsed_sec": result["summary"]["elapsed_sec"],
    })


def _safe_name(text: str, limit: int = 60) -> str:
    """替换 Windows 文件名不允许的字符。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(text or "")).strip(" ._")
    return (cleaned or "未命名")[:limit]


_PLATFORM_LINK = re.compile(
    r"""https?://(?:[\w-]+\.)*chaoxing\.com(?::\d+)?/[^\s<>"'，。；、）)\]]*""", re.I
)
_PRIVATE_PARAMETER = re.compile(
    r"(?:[?&]|&amp;)(?:enc|workEnc|cpi|token|access_token|workId|answerId)=", re.I
)


def strip_work_links(text: str) -> str:
    """保留普通参考资料链接，去掉作业地址和含会话参数的学习通网址。"""
    def redact(match):
        url = match[0]
        if any(part in url.lower() for part in ("/work/task", "/work/dowork")) or _PRIVATE_PARAMETER.search(url):
            return "[学习通链接已省略]"
        return url

    return _PLATFORM_LINK.sub(redact, text)


def _code_block(body: str) -> str:
    fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", body)), default=0))
    return f"{fence}\n{body}\n{fence}"


def to_markdown(task: dict[str, Any]) -> str:
    """按大题和小题排版，保留示例和程序模板的原始空行。"""
    summary = task.get("summary") or {}
    meta = [task.get("state_text") or "状态未知"]
    if task.get("is_expired"):
        meta.append("已过期")
    elif task.get("remain_text"):
        meta.append(f"同步时{task['remain_text']}")
    if summary.get("total"):
        meta.append(f"共 {summary['total']} 道题")
    if summary.get("score"):
        meta.append(f"{summary['score']} 分")
    if task.get("fetched_at"):
        meta.append(f"保存于 {task['fetched_at']}")
    blocks = [f"# {task['course_name']} · {task['title']}", " · ".join(meta)]
    if task.get("from_cache"):
        blocks.append("> 这是上次保存的记录，截止时间请以学习通为准。")
    if task.get("requirement"):
        blocks.append("> " + task["requirement"])
    elif task.get("error") and not task.get("from_cache"):
        blocks.append("> 未能读全这份作业，请到学习通查看原文。")

    last_section = None
    for q in task.get("questions") or []:
        section = q.get("section") or ""
        if section and section != last_section:
            blocks.append(f"## {section}")
            last_section = section
        level = "###" if section else "##"
        details = [q.get("typename") or q.get("answer_kind") or "题目"]
        if q.get("score") is not None:
            details.append(f"{q['score']} 分")
        if q.get("need_upload"):
            details.append("需交附件")
        blocks.append(f"{level} 第 {q.get('number') or '?'} 题（{'，'.join(details)}）")
        if q.get("title"):
            blocks.append(f"**{q['title']}**")

        sections = {k: v for k, v in (q.get("sections") or {}).items() if v}
        if not sections and q.get("body_text") and q["body_text"] != q.get("title"):
            blocks.append(q["body_text"])
        for name, body in sections.items():
            if name not in ("_intro", q.get("title")):
                blocks.append(f"{level}# {name}")
            blocks.append(_code_block(body) if name.startswith(("示例", "样例")) else body)
        if q.get("options"):
            blocks.append("\n".join(f"- {opt}" for opt in q["options"]))
        if q.get("code_template"):
            blocks.extend((f"{level}# 代码模板", _code_block(q["code_template"])))
        if q.get("language"):
            blocks.append(f"> 语言编号 {q['language']}")
        if q.get("warnings"):
            blocks.append("> " + "。".join(q["warnings"]))

    if not task.get("questions") and task.get("fallback_text") and not task.get("requirement"):
        blocks.extend(("## 页面正文", task["fallback_text"]))
    return strip_work_links("\n\n".join(blocks)) + "\n"


def save_tasks(result: dict[str, Any]) -> tuple[Path, list[Path]]:
    """保存题目索引、单份作业和总表。"""
    config.ensure_dirs()
    config.write_json(config.TASKS_JSON, result)

    config.TASKS_DIR.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    seen_names = set()
    for task in result.get("tasks") or []:
        name = f"{_safe_name(task.get('course_name'))}_{_safe_name(task.get('title'))}.md"
        if name.casefold() in seen_names:
            name = f"{name[:-3]}_{_safe_name(task.get('work_id') or str(len(seen_names)), 20)}.md"
        seen_names.add(name.casefold())
        path = config.TASKS_DIR / name
        try:
            path.write_text(to_markdown(task), encoding="utf-8")
            written.append(path)
        except OSError:
            pass

    if written:
        combined = config.TASKS_DIR / "全部题目.md"
        try:
            head = (f"# 全部作业题目\n\n保存于 {result.get('fetched_at')}\n"
                    f"共 {result.get('summary', {}).get('ok', 0)} 份、"
                    f"{result.get('summary', {}).get('questions', 0)} 道题\n\n---\n\n")
            body = "\n\n---\n\n".join(to_markdown(t) for t in result.get("tasks") or [] if t.get("ok"))
            combined.write_text(head + body, encoding="utf-8")
            written.append(combined)
        except OSError:
            pass

    _log(f"题目已保存到 {config.TASKS_DIR}，共 {len(written)} 个文件。")
    return config.TASKS_JSON, written


def load_tasks() -> dict[str, Any] | None:
    """读取本地题目索引。"""
    try:
        if config.TASKS_JSON.exists():
            return json.loads(config.TASKS_JSON.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return None
