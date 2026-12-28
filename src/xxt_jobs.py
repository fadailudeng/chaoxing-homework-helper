"""协调同步、看题和作业窗口对同一登录目录的使用。"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import Future, TimeoutError
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import browser
import config
import drafts
import login
import parser as hwparser
import report
import scanner
import tasks

_lock = threading.RLock()
_idle = threading.Condition(_lock)
_cancel = threading.Event()
_homework_open = threading.Event()
_operation = ""
_revision = 0
_task_revision = 0
_last_auto = 0.0
_BUSY_TEXT = {
    "scan": "正在同步作业。停止同步后可以继续。",
    "tasks": "正在读取题目，请稍等。",
    "homework": "请先关掉当前的作业窗口。",
    "verify": "请先完成学习通验证。",
    "courses": "正在读取课程列表，请稍等。",
    "closing": "助手正在关闭，请稍后重新打开。",
}


def _empty():
    return dict(running=False, phase="idle", message="", log=[], done=0, total=0, error=None)


_state = dict(_empty(), data=None, courses=None)
_task_state = dict(_empty(), result=None)
_unblock_state = _empty()


def _read(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load():
    global _revision, _task_revision
    data = _read(config.RESULT_JSON)
    saved = tasks.load_tasks()
    with _lock:
        _state.update(data=data if isinstance(data, dict) and isinstance(data.get("courses"), list)
                      else None, courses=_read(config.COURSES_CACHE))
        _task_state["result"] = saved if isinstance(saved, dict) else None
        _revision = _task_revision = time.time_ns()


def _set(**kw):
    global _revision
    with _lock:
        _state.update(kw)
        if "data" in kw:
            _revision += 1


def _update(state, **kw):
    with _lock:
        state.update(kw)


def _log(state, text, tag=""):
    with _lock:
        state["log"].append({"t": time.strftime("%H:%M:%S"), "m": text, "tag": tag})
        del state["log"][:-80]


def preferences():
    raw = _read(config.SELECTION_JSON)
    if isinstance(raw, list):
        return {"course_ids": raw}
    if not isinstance(raw, dict):
        return {}
    if not isinstance(raw.get("course_ids"), list):
        raw.pop("course_ids", None)
    return raw


def remember(**changes):
    with _lock:
        config.write_json(config.SELECTION_JSON, {**preferences(), **changes})


def get_selection() -> list[str] | None:
    ids = preferences().get("course_ids")
    return list(dict.fromkeys(str(x) for x in ids)) if isinstance(ids, list) and ids else None


def get_speed() -> str:
    speed = preferences().get("speed")
    return speed if isinstance(speed, str) and speed in config.SPEED_PRESETS else "standard"


def speed_options():
    return [dict(id=key, label=val["label"], desc=val["desc"],
                 sec_per_course=round(sum(val["course"]) / 2 + 0.4, 2))
            for key, val in config.SPEED_PRESETS.items()]


def _public(state):
    return {**{k: state[k] for k in ("running", "phase", "message", "done", "total", "error")},
            "log": list(state["log"]), "operation": _operation,
            "busy": bool(_operation or _homework_open.is_set()),
            "busy_message": _BUSY_TEXT.get(_operation, "")}


def snapshot(since=None):
    with _lock:
        prefs = preferences()
        out = dict(_public(_state), revision=str(_revision), homework_open=_homework_open.is_set(),
                   selected_count=len(prefs.get("course_ids") or []),
                   courses_count=len(_state["courses"] or []),
                   auto_sync=prefs.get("auto_sync", True), auto_due=auto_due(prefs),
                   scan_reason=_state.get("reason"),
                   task_revision=str(_task_revision), verify=_public(_unblock_state),
                   task_info=_public(_task_state))
        if str(_revision) != since:
            out["data"] = _state["data"]
        return out


def task_snapshot(since=None):
    with _lock:
        out = dict(_public(_task_state), revision=str(_task_revision))
        if str(_task_revision) != since:
            out["result"] = _task_state["result"]
        return out


def unblock_snapshot():
    with _lock:
        return _public(_unblock_state)


def task_index():
    with _lock:
        data = _state["data"]
        return dict(candidates=tasks.count_candidates(data), scanned_at=(data or {}).get("scanned_at"),
                    saved=drafts.with_copy_guides(data, _task_state["result"]),
                    speed=get_speed(), speeds=speed_options(),
                    revision=str(_task_revision))


def busy_error():
    with _lock:
        return _BUSY_TEXT.get(_operation, "请稍等，上一项操作还没结束。")


def reserve(operation: str) -> bool:
    global _operation
    with _lock:
        if _operation or _homework_open.is_set():
            return False
        _operation = operation
        if operation == "scan":
            _cancel.clear()
        return True


def release():
    global _operation
    with _lock:
        _operation = ""
        _idle.notify_all()


def stop_scan():
    with _lock:
        if _operation != "scan":
            return False
        _cancel.set()
        _set(message="正在停止，已同步的作业会保留")
        return True


def interrupt_auto():
    """打开作业时可中断自动同步，手动同步由用户停止。"""
    with _idle:
        if _operation == "scan" and _state.get("reason") == "auto":
            _cancel.set()
            _set(message="正在暂停同步，准备打开作业…")
            _idle.wait_for(lambda: _operation != "scan", timeout=35)
        return not _operation


def auto_due(prefs=None):
    """判断本次启动是否需要同步。发生中断后等待用户手动重试。"""
    data = _state.get("data") or {}
    if prefs is None:
        prefs = preferences()
    if (not prefs.get("auto_sync", True) or not config.STATE_JSON.is_file()
            or not data or data.get("aborted_reason") or data.get("cancelled")
            or _operation or _state["phase"] in ("aborted", "error", "cancelled")):
        return False
    try:
        age = time.time() - datetime.fromisoformat(data["scanned_at"]).timestamp()
        last = max(_last_auto, float(prefs.get("last_auto", 0)))
    except (TypeError, ValueError, KeyError):
        return False
    return age >= 3600 and time.time() - last >= 3600


def _friendly_error(exc):
    if isinstance(exc, scanner.AccessPaused):
        return str(exc)
    details = str(exc)
    if "用户数据目录" in details or "助手已经在运行" in details:
        return "另一个学习通窗口还开着，请关闭后重试。"
    if "浏览器启动失败" in details or "Executable doesn't exist" in details:
        return "打不开 Microsoft Edge，请确认已安装且能正常运行。"
    if isinstance(exc, OSError):
        return "无法读写本地数据，请检查磁盘空间和文件权限。"
    if "已关闭" in details or "closed" in details.lower():
        return "学习通窗口已关闭。需要时可以重新同步。"
    return "更新失败，请检查网络后重试。已有记录会保留。"


def _launch(operation, state, worker, *args, settings=None):
    if not reserve(operation):
        return False
    try:
        if settings:
            remember(**settings)
        if operation in ("scan","tasks"):
            _update(_unblock_state, **_empty())
        _update(state, **dict(_empty(), running=True, phase="starting", message="正在连接学习通…"))

        def run():
            try:
                worker(*args)
            except scanner.VerificationRequired:
                _update(state, phase="aborted", message="请在学习通窗口完成验证。",
                        error="verification")
            except scanner.LoginRequired as exc:
                _update(state, phase="error", message=str(exc), error="login")
            except Exception as exc:  # 底层异常可能含有带参数的作业链接。
                _update(state, phase="error", message=_friendly_error(exc), error=type(exc).__name__)
                _log(state, f"操作中断（{type(exc).__name__}）", "err")
            finally:
                with _lock:
                    _update(state, running=False)
                    release()
        threading.Thread(target=run, daemon=True, name="xxt-" + operation).start()
    except Exception:
        _update(state, running=False)
        release()
        raise
    return True


@contextmanager
def session(state=None, *, interactive=True):
    """先检查当前浏览器会话，只有确认需要用户操作时才打开登录窗口。"""
    if state is None:
        state = _state
    with browser.single_instance():
        existing = config.STATE_JSON.is_file() or (config.BROWSER_PROFILE_DIR / "Default").is_dir()
        if existing or not interactive:
            with browser.open_context(headless=True, manual=True) as ctx:
                try:
                    courses = scanner.fetch_course_list(ctx)
                except scanner.LoginRequired:
                    courses = login.resume(ctx)
                if courses is not None:
                    browser.save_login_state(ctx)
                    yield ctx, courses
                    browser.save_login_state(ctx)
                    return
                if not interactive:
                    raise scanner.LoginRequired("请点「同步作业」检查登录状态。")

        def progress(message):
            _update(state, phase="waiting_login", message=message)

        progress("正在检查学习通窗口的登录状态…")
        with browser.open_context(headless=False, manual=True, restore=not existing) as ctx:
            try:
                courses = scanner.fetch_course_list(ctx)
            except scanner.LoginRequired:
                courses = login.wait(ctx, progress, lambda: _cancel.is_set() and _operation == "scan")
            if not browser.save_login_state(ctx):
                # 无法写快照时继续使用刚确认的会话。
                yield ctx, courses
                return
        with browser.open_context(headless=True, manual=True) as ctx:
            yield ctx, courses
            browser.save_login_state(ctx)


def get_courses(force=False):
    with _lock:
        cached = _state.get("courses") or []
    if force:
        if not reserve("courses"):
            return dict(ok=False, error=busy_error())
        try:
            with session(_state) as (_, courses):
                cached = courses
                scanner._cache_courses(cached)
                _set(courses=cached, phase="idle", message="", error=None)
        except Exception as exc:
            _set(phase="idle", message="")
            return dict(ok=False, error=str(exc) if isinstance(exc, (scanner.LoginRequired,
                        scanner.VerificationRequired)) else _friendly_error(exc))
        finally:
            release()
    with _lock:
        previous = (_state.get("data") or {}).get("courses") or []
        last = {str(c.get("course_id")): dict(hwparser.summarize(c.get("homeworks") or []),
                error=c.get("error")) for c in previous}
    return dict(ok=True, total=len(cached), selected=get_selection(), speed=get_speed(),
                speeds=speed_options(), courses=[
                    dict(course_id=c.get("course_id"), name=c.get("name"), teacher=c.get("teacher"),
                         last=last.get(str(c.get("course_id")))) for c in cached or previous
                ])


def _scan_worker(max_courses=None, only_course_ids=None, speed=None, reason="manual"):
    quick = reason == "after_work"
    _set(phase="checking", message="正在更新这门课的提交状态…" if quick else "正在检查登录状态…")
    with session(_state, interactive=reason == "manual") as (ctx, courses):
        _set(courses=courses)
        scope = {str(c["course_id"]) for c in courses}
        selected = scope.intersection(only_course_ids) if only_course_ids else scope
        if only_course_ids and not selected:
            scanner._cache_courses(courses)
            _set(phase="error", message="上次选的课已不在列表里，请重新选课。", error="selection")
            return
        if not courses:
            _set(phase="error", message="没有找到课程，请确认账号和选课情况。", error="empty")
            return
        count = min(len(selected), max_courses or config.MAX_COURSES)
        _set(phase="scanning", done=0, total=count,
             message="正在更新这门课的提交状态…" if quick else "正在同步作业…")

        def progress(done, total, name, stats, err):
            _set(done=done, total=total)
            _log(_state, f"{name} · " + ("更新失败" if err else f"{stats['pending']} 份待办"),
                 "err" if err else "")

        result = scanner.scan_all(ctx, courses=courses, only_course_ids=only_course_ids,
                                  max_courses=max_courses, speed=speed, on_progress=progress,
                                  cancel=_cancel)
    if result.get("cancelled") and not result["courses"]:
        _set(phase="cancelled", message="已停止同步，保留上次记录。")
        return
    stopped = result.get("cancelled")
    if stopped and reason == "auto":
        # 只同步了部分课程时，下一次启动仍需检查更新。
        result["quick_update"] = True
        result.pop("cancelled")
    if quick:
        result["quick_update"] = True
    merged = scanner.save(result, enrolled=courses)
    _set(data=merged)
    try:
        report.render(merged)
    except OSError:
        _log(_state, "作业已保存，但离线看板未能生成。", "err")

    failed = sum(bool(c.get("error")) for c in result["courses"])
    scanned = len(result["courses"])
    if result.get("aborted_reason"):
        _set(phase="aborted", message=f"已同步 {scanned} 门课，请先完成学习通验证。", error="verification")
    elif stopped:
        _set(phase="cancelled", message=f"已停止，本次已同步 {scanned} 门课。")
    elif failed:
        _set(phase="partial", message=f"{failed} 门课没有更新完，已保留上次记录。", error="partial")
    elif quick:
        _set(phase="done", message="这门课的提交状态已更新。")
    else:
        message = f"已同步 {scanned} 门课"
        if only_course_ids and len(selected) < len(only_course_ids):
            message += "，部分已选课程不在当前列表中"
        elif len(selected) > count:
            message += f"，还有 {len(selected) - count} 门未同步"
        _set(phase="done", message=message)


def start_scan(max_courses=None, only_course_ids=None, speed=None, *,
               reason="manual", settings=None):
    global _last_auto
    with _lock:
        if reason == "auto":
            if not auto_due():
                return False
            _last_auto = time.time()
            settings = {"last_auto": _last_auto}
        ids = get_selection() if only_course_ids is None else only_course_ids
        started = _launch("scan", _state, _scan_worker, max_courses, ids or None,
                          speed or get_speed(), reason, settings=settings)
        if started:
            _state["reason"] = reason
        return started


def _task_worker(include_expired, max_items, speed, url):
    global _task_revision
    with _lock:
        homework = _state.get("data")
    targets = tasks.collect_targets(homework, include_expired=include_expired)
    if url:
        targets = [t for t in targets if t["url"] == url]
    if max_items:
        targets = targets[:max_items]
    if not targets:
        _update(_task_state, phase="done", message="没有可读的待办，请先同步作业。")
        return
    _update(_task_state, total=len(targets), message="正在读取题目…")
    with session(_task_state) as (ctx, courses):
        enrolled = {str(c["course_id"]): c for c in courses}
        allowed = {str(c["course_id"]) for c in homework["courses"]
                   if str(c["course_id"]) in enrolled and all(
                       not c.get(k) or str(c[k]) == str(enrolled[str(c["course_id"])].get(k))
                       for k in ("class_id", "cpi"))}
        if any(t["course_id"] not in allowed for t in targets):
            raise scanner.LoginRequired("课程与当前登录账号不匹配，请先同步作业。")
        _update(_task_state, phase="fetching", message="正在读取题目…")

        def progress(done, total, item, stats, err):
            _update(_task_state, done=done, total=total)
            _log(_task_state, item["title"] + (" · 未读到题目" if err else f" · {stats['total']} 道题"),
                 "err" if err else "")

        result = tasks.fetch_all(ctx, targets, speed=speed, on_progress=progress)
    s = result["summary"]
    if result["tasks"]:
        saved = tasks.merge_tasks(result, _task_state["result"], homework)
        tasks.save_tasks(saved)
        with _lock:
            _task_revision += 1
            _update(_task_state, result=saved)
    if result.get("aborted_reason"):
        _update(_task_state, phase="aborted", error="verification", message="学习通要求验证，已保存读到的题目。")
    elif s["failed"] == 1 and len(targets) == 1 and result["tasks"][0].get("requirement"):
        _update(_task_state, phase="partial", message="请先到学习通完成要求的章节任务点。")
    elif s["failed"]:
        _update(_task_state, phase="partial", message=f"已读取 {s['ok']} 份，{s['failed']} 份请打开原作业查看。")
    else:
        _update(_task_state, phase="done", message=f"已读取 {s['ok']} 份作业，共 {s['questions']} 道题。")


def start_task_fetch(include_expired=False, max_items=None, speed=None, url=None):
    return _launch("tasks", _task_state, _task_worker, include_expired, max_items, speed or get_speed(), url)


def verify_in_browser(timeout_sec=300):
    """等待用户在学习通页面完成验证。"""
    with browser.single_instance(), browser.open_context(headless=False, manual=True) as ctx:
        page = browser.first_page(ctx)
        cached = _state["courses"] or []
        course = cached[0] if cached else None
        if not course:
            courses = scanner.fetch_course_list(ctx)
            course = courses[0] if courses else None
        if not course:
            raise scanner.LoginRequired("请先登录并同步作业。")
        page.goto(scanner._middle_url(course), timeout=config.REQUEST_TIMEOUT_MS, wait_until="domcontentloaded")
        page.bring_to_front()
        _update(_unblock_state, phase="waiting", message="请在学习通页面完成验证。")
        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            if page.is_closed():
                raise scanner.LoginRequired("已关闭验证窗口，请重新验证。")
            try:
                html = page.content()
            except Exception:
                page.wait_for_timeout(1000)
                continue
            if (not hwparser.looks_like_verify_page(html)
                    and not hwparser.looks_like_login_page(html)
                    and scanner.extract_work_enc(html, page.url)):
                browser.save_login_state(ctx)
                _update(_unblock_state, phase="done", message="验证已完成，请重新同步或读取题目。")
                return
            page.wait_for_timeout(1000)
        _update(_unblock_state, phase="error", message="等待验证超时，请稍后重试。", error="timeout")


def start_unblock():
    return _launch("verify", _unblock_state, verify_in_browser)


def _course_for(url):
    with _lock:
        for course in (_state.get("data") or {}).get("courses", []):
            for h in course.get("homeworks") or []:
                if h.get("url") == url:
                    return str(course.get("course_id")), h.get("state") in hwparser.PENDING_STATES
    return None, False


def _open_homework_window(url: str, started: Future, fill=None):
    cid, needs_refresh = _course_for(url)
    opened = False
    try:
        with browser.single_instance(), browser.open_context(headless=False, manual=True) as ctx:
            page = browser.first_page(ctx)

            def remember_login():
                if tasks.is_homework_url(page.url):
                    browser.save_login_state(ctx)

            page.on("domcontentloaded", remember_login)
            page.goto(url, wait_until="commit", timeout=config.REQUEST_TIMEOUT_MS)
            opened = True
            if fill is None:
                started.set_result(None)
            else:
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=config.REQUEST_TIMEOUT_MS)
                    started.set_result(drafts.apply_to_page(page, *fill))
                except drafts.DraftError as exc:
                    started.set_result(str(exc))
                except Exception:
                    started.set_result("未能确认填入结果。请检查打开的作业窗口，助手不会提交。")
            ctx.wait_for_event("close", timeout=0)
    except Exception as exc:
        if not started.done():
            started.set_result(_friendly_error(exc))
    finally:
        with _lock:
            _homework_open.clear()
            release()
            if opened and needs_refresh and cid and _state["phase"] != "aborted":
                # 提交状态以学习通重新返回的结果为准。
                start_scan(only_course_ids=[cid], reason="after_work")


def open_homework(url):
    if not tasks.is_homework_url(url) or not _course_for(url)[0]:
        return "请先同步，再从看板打开这份作业。"
    if not reserve("homework"):
        return busy_error()
    _homework_open.set()
    return _launch_homework(url, None)


def _launch_homework(url, fill):
    started = Future()
    try:
        threading.Thread(target=_open_homework_window, args=(url, started, fill), daemon=True).start()
    except Exception:
        _homework_open.clear()
        release()
        raise
    try:
        return started.result(timeout=55)
    except TimeoutError:
        return "正在打开，请查看学习通窗口。"


def draft_sheet(payload, *, preparing=False):
    with _lock:
        sheet = drafts.prepare(_state.get("data"), _task_state.get("result"), payload)
        if not preparing and payload.get("sheet") != sheet.code:
            raise drafts.DraftError("题目记录已有变化，请重新打开这份作业的草稿。")
        return sheet


def fill_draft(payload):
    with _lock:
        sheet = draft_sheet(payload)
        answers = sheet.validate(payload.get("answers"))
        if not reserve("homework"):
            raise drafts.DraftError(busy_error())
        _homework_open.set()
    result = _launch_homework(sheet.target["url"], (sheet, answers))
    if not isinstance(result, dict):
        raise drafts.DraftError(result or "未能核对填入结果，请查看学习通窗口。")
    return result
