"""通过已登录的学习通会话读取课程和作业，合并本次更新与已有记录。"""
from __future__ import annotations

import json
import random
import re
import time
from datetime import datetime
from typing import Any

import browser
import config
import parser as hwparser


class LoginRequired(RuntimeError):
    """需要重新登录。"""


class AccessPaused(RuntimeError):
    """平台限制了访问，停止本轮请求。"""


def check_response(status: int) -> None:
    if status == 429:
        raise AccessPaused("学习通暂时限制了访问频率，请稍后再试。")
    if status in (401, 403):
        raise LoginRequired("学习通暂时无法访问，请确认登录状态。")
    if status >= 400:
        raise RuntimeError(f"学习通页面暂时无法读取（HTTP {status}）。")


class VerificationRequired(RuntimeError):
    """课程或作业页要求手动验证。"""


def init_headers(ctx) -> dict[str, str]:
    """当前浏览器会话共用一组请求头。"""
    headers = getattr(ctx, "_xxt_headers", None)
    if isinstance(headers, dict):
        return headers
    ua = ""
    try:
        ua = browser.first_page(ctx).evaluate("navigator.userAgent") or ""
    except Exception:  # noqa: BLE001
        pass
    headers = {
        "Referer": "https://mooc1.chaoxing.com/",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    if ua:
        headers["User-Agent"] = ua
    ctx._xxt_headers = headers
    return headers


def _dump(name: str, text: str) -> None:
    if not config.DEBUG_HTML:
        return
    try:
        config.RAW_HTML_DIR.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^\w\-.一-鿿]", "_", str(name))[:100]
        (config.RAW_HTML_DIR / f"{safe}.html").write_text(text or "", encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


def _log(msg: str) -> None:
    print(msg, flush=True)
    try:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        with config.SCAN_LOG.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n")
    except Exception:  # noqa: BLE001
        pass


def _pause(bounds: tuple[float, float]) -> None:
    """按同步设置等待下一次请求。"""
    lo, hi = bounds
    time.sleep(random.uniform(lo, hi))


def _cache_courses(courses: list[dict[str, Any]]) -> None:
    """保存完整课程列表供选课窗口使用。"""
    try:
        config.ensure_dirs()
        config.write_json(config.COURSES_CACHE, courses)
    except Exception:  # noqa: BLE001
        pass


def course_list_url():
    return f"{config.COURSE_LIST_API}?view=json&rss=1"


def fetch_course_list(ctx) -> list[dict[str, Any]]:
    """读取当前账号已加入的课程。"""
    resp = ctx.request.get(course_list_url(), timeout=config.REQUEST_TIMEOUT_MS, headers=init_headers(ctx))
    return parse_course_response(resp)


def parse_course_response(resp) -> list[dict[str, Any]]:
    body = resp.text()
    if hwparser.looks_like_verify_page(body):
        raise VerificationRequired("请在学习通完成图片验证")
    check_response(resp.status)
    if resp.status != 200:
        raise LoginRequired(f"暂时无法读取课程列表（HTTP {resp.status}）。请重新登录。")
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        _dump("course_list_raw", body)
        raise LoginRequired("课程列表未能加载，请重新登录。") from exc

    if not isinstance(data, dict) or data.get("result") not in (1, "1"):
        _dump("course_list_raw", body)
        raise LoginRequired("请先登录学习通")
    if not isinstance(data.get("channelList"), list):
        raise LoginRequired("没有读取到课程列表，请重新登录")

    courses: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for channel in data.get("channelList") or []:
        content = channel.get("content") or {}
        course_infos = ((content.get("course") or {}).get("data")) or []
        if not course_infos:
            continue
        info = course_infos[0]
        course_id = info.get("id")
        class_id = content.get("id")
        cpi = content.get("cpi")
        if not (course_id and class_id and cpi):
            continue
        # 同一班级可能出现在多个课程分组。
        if str(course_id) in seen_ids:
            continue
        seen_ids.add(str(course_id))
        courses.append(
            {
                "course_id": str(course_id),
                "class_id": str(class_id),
                "cpi": str(cpi),
                "name": (info.get("name") or "未命名课程").strip(),
                "teacher": (info.get("teacherfactor") or "").strip(),
                "is_retired": content.get("isretire", 0),
                "end_date": content.get("endDate") or "",
            }
        )
    return courses


_ENC_PATTERNS = (
    re.compile(r'id=["\']workEnc["\'][^>]*?value=["\']([0-9a-fA-F]{32})'),
    re.compile(r'value=["\']([0-9a-fA-F]{32})["\'][^>]*?id=["\']workEnc["\']'),
    re.compile(r'workEnc["\']?\s*[:=]\s*["\']([0-9a-fA-F]{32})'),
    re.compile(r'enc["\']?\s*[:=]\s*["\']([0-9a-fA-F]{32})'),
    re.compile(r"enc=([0-9a-fA-F]{32})"),
)


def extract_work_enc(html: str, url: str = "") -> str | None:
    """从课程页或跳转地址中读取作业入口参数。"""
    text = html or ""
    for pattern in _ENC_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(1)
    if url:
        match = re.search(r"[?&]enc=([0-9a-fA-F]{32})", url)
        if match:
            return match.group(1)
    return None


def _middle_url(course: dict[str, Any]) -> str:
    return (
        f"{config.COURSE_MIDDLE_URL}?courseid={course['course_id']}"
        f"&clazzid={course['class_id']}&cpi={course['cpi']}&ismooc2=1&v=2"
    )


def get_work_enc(ctx, page, course: dict[str, Any]) -> tuple[str | None, str]:
    """直接响应缺少作业入口时，等待浏览器加载课程页再读取。"""
    middle = _middle_url(course)
    first_err = ""
    try:
        resp = ctx.request.get(middle, timeout=config.REQUEST_TIMEOUT_MS, headers=init_headers(ctx))
        html = resp.text()
        if hwparser.looks_like_verify_page(html):
            _dump(f"verify_{course['course_id']}", html)
            raise VerificationRequired("请在学习通窗口完成图片验证。")
        check_response(resp.status)
        enc = extract_work_enc(html, resp.url)
        if enc:
            return enc, ""
        _dump(f"middle_{course['course_id']}", html)
        first_err = "课程页没有提供作业入口"
    except (VerificationRequired, LoginRequired, AccessPaused):
        raise
    except Exception as exc:  # noqa: BLE001
        first_err = f"课程页读取失败（{type(exc).__name__}）"

    try:
        response = page.goto(middle, timeout=config.REQUEST_TIMEOUT_MS, wait_until="domcontentloaded")
        content = page.content()
        if hwparser.looks_like_verify_page(content):
            raise VerificationRequired("请在学习通完成图片验证")
        if response:
            check_response(response.status)
        enc = extract_work_enc(content, page.url)
        if enc:
            return enc, ""
    except (VerificationRequired, LoginRequired, AccessPaused):
        raise
    except Exception as exc:  # noqa: BLE001
        return None, f"{first_err}。浏览器打开课程页失败（{type(exc).__name__}）。"

    return None, first_err


def fetch_work_page(ctx, course: dict[str, Any], enc: str, page_num: int) -> str:
    url = (
        f"{config.WORK_LIST_URL}?courseId={course['course_id']}"
        f"&classId={course['class_id']}&cpi={course['cpi']}"
        f"&enc={enc}&pageNum={page_num}"
    )
    resp = ctx.request.get(url, timeout=config.REQUEST_TIMEOUT_MS, headers=init_headers(ctx))
    text = resp.text()
    if hwparser.looks_like_verify_page(text):
        _dump(f"verify_work_{course['course_id']}", text)
        raise VerificationRequired("请在学习通窗口完成图片验证。")
    check_response(resp.status)
    if hwparser.looks_like_login_page(text):
        raise LoginRequired(f"请重新登录后再查看《{course['name']}》的作业。")
    return text


def _item_key(item: dict[str, Any]) -> str:
    """优先使用作业编号去重。"""
    wid = item.get("work_id")
    if wid:
        return f"id:{wid}"
    return f"t:{item.get('title')}|{item.get('status_raw')}"


def _has_more(page_items: list[dict[str, Any]], total_pages: int, page_num: int) -> bool:
    """分页栏可能缺失。当前页已满时再检查一页。"""
    if total_pages > page_num:
        return True
    if not page_items:
        return False
    return len(page_items) >= config.PAGE_SIZE_GUESS


def scan_course(
    ctx,
    page,
    course: dict[str, Any],
    page_delay: tuple[float, float] | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """按页读取一门课，失败时保留已读到的作业。"""
    page_delay = page_delay or config.PAGE_DELAY_SEC
    enc, why = get_work_enc(ctx, page, course)
    if not enc:
        return [], why or "未找到作业入口"

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    page_num = 1
    while page_num <= config.MAX_PAGES:
        last_err: Exception | None = None
        html = ""
        for attempt in range(config.RETRY + 1):
            try:
                html = fetch_work_page(ctx, course, enc, page_num)
                last_err = None
                break
            except (LoginRequired, VerificationRequired, AccessPaused):
                raise
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                _pause((0.8 * (attempt + 1), 1.4 * (attempt + 1)))
        if last_err is not None:
            return items, f"第 {page_num} 页读取失败（{type(last_err).__name__}）"

        if page_num == 1:
            _dump(f"worklist_{course['course_id']}", html)

        page_items = hwparser.parse_homework_list(html)
        fresh = []
        observed = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for it in page_items:
            key = _item_key(it)
            if key not in seen:
                seen.add(key)
                it["observed_at"] = observed
                fresh.append(it)

        # 超过末页时，接口有时会重复返回第一页。
        if page_items and not fresh:
            break

        items.extend(fresh)

        if not _has_more(page_items, hwparser.parse_total_pages(html), page_num):
            break
        page_num += 1
        _pause(page_delay)
    return items, None


def scan_all(
    ctx,
    *,
    courses: list[dict[str, Any]] | None = None,
    only_course_ids: list[str] | None = None,
    skip_retired: bool | None = None,
    max_courses: int | None = None,
    speed: str | None = None,
    on_progress=None,
    cancel=None,
) -> dict[str, Any]:
    """按选课范围同步，逐门更新进度。"""
    skip_retired = config.SKIP_RETIRED if skip_retired is None else skip_retired
    max_courses = config.MAX_COURSES if max_courses is None else max_courses
    course_delay, page_delay = config.speed_preset(speed)
    _log(f"课程间隔 {course_delay[0]} 到 {course_delay[1]} 秒")

    init_headers(ctx)
    page = browser.first_page(ctx)

    courses = courses if courses is not None else fetch_course_list(ctx)
    if not courses:
        raise LoginRequired("没有找到课程，请确认账号和选课情况。")
    _log(f"共 {len(courses)} 门课")
    _cache_courses(courses)

    if skip_retired:
        scoped = [c for c in courses if str(c["is_retired"]) in ("0", "None")]
        skipped = len(courses) - len(scoped)
        _log(f"已跳过 {skipped} 门标有归档的课程")
    else:
        scoped = list(courses)
        skipped = 0
    if only_course_ids:
        wanted = {str(x) for x in only_course_ids}
        before = len(scoped)
        scoped = [c for c in scoped if str(c["course_id"]) in wanted]
        _log(f"已选 {len(scoped)} / {before} 门课")
    scoped = scoped[:max_courses]
    _log(f"本次同步 {len(scoped)} 门课")

    started = time.time()
    result_courses: list[dict[str, Any]] = []
    aborted: str | None = None
    for idx, course in enumerate(scoped, 1):
        if cancel and cancel.is_set():
            break
        t0 = time.time()
        try:
            items, err = scan_course(ctx, page, course, page_delay=page_delay)
        except VerificationRequired as exc:
            # 保留已读结果，等待用户验证后再同步。
            aborted = str(exc)
            _log(f"第 {idx}/{len(scoped)} 门课需要验证。{exc}")
            break
        except (LoginRequired, AccessPaused):
            raise
        except Exception as exc:  # noqa: BLE001
            items, err = [], f"读取失败（{type(exc).__name__}）"

        stats = hwparser.summarize(items)
        course = dict(course, homeworks=items, stats=stats, error=err,
                      updated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        result_courses.append(course)

        cost = time.time() - t0
        flag = "OK " if not err else "ERR"
        _log(
            f"{flag} [{idx}/{len(scoped)}] {course['name']}"
            f"  作业 {stats['total']} 份，待办 {stats['pending']} 份  ({cost:.1f}s)"
            + (f"  {err}" if err else "")
        )
        if on_progress:
            try:
                on_progress(idx, len(scoped), course["name"], stats, err)
            except Exception:  # noqa: BLE001
                pass
        if idx < len(scoped):
            if cancel is not None:
                cancel.wait(random.uniform(*course_delay))
            else:
                _pause(course_delay)

    all_items = [hw for c in result_courses for hw in c["homeworks"]]
    overall = hwparser.summarize(all_items)
    overall["courses_total"] = len(courses)
    overall["courses_scanned"] = len(result_courses)
    overall["courses_skipped"] = skipped
    overall["elapsed_sec"] = round(time.time() - started, 1)
    _log(f"同步用时 {overall['elapsed_sec']} 秒")

    result: dict[str, Any] = {
        "scanned_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "courses": result_courses,
        "summary": overall,
    }
    if aborted:
        result["aborted_reason"] = aborted
        result["aborted_at"] = len(result_courses)
    elif cancel and cancel.is_set() and len(result_courses) < len(scoped):
        result["cancelled"] = True
    return result


def save(result: dict[str, Any], *, merge: bool = True,
         enrolled: list[dict] | None = None) -> dict[str, Any]:
    """合并并保存作业列表。"""
    config.ensure_dirs()
    if merge:
        result = _merge_with_previous(result, enrolled=enrolled)
    config.write_json(config.RESULT_JSON, result)
    _log(f"结果已写入 {config.RESULT_JSON}")
    return result


def _merge_with_previous(result: dict[str, Any], *,
                         enrolled: list[dict] | None = None) -> dict[str, Any]:
    """保留未更新课程的原始时间，避免重算时延长倒计时。"""
    try:
        previous = json.loads(config.RESULT_JSON.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return result

    if not isinstance(previous, dict):
        return result
    fresh = list(result.get("courses") or [])
    index = {str(c.get("course_id")): i for i, c in enumerate(fresh)}
    valid = {str(c["course_id"]): c for c in enrolled} if enrolled is not None else None
    kept: list[dict[str, Any]] = []
    for course in previous.get("courses") or []:
        cid = str(course.get("course_id"))
        if valid is not None and (cid not in valid or any(
            course.get(k) and str(course[k]) != str(valid[cid].get(k))
            for k in ("class_id", "cpi")
        )):
            continue
        stamp = course.get("updated_at") or course.get("cached_at") or previous.get("scanned_at")
        if cid in index:
            i = index[cid]
            current = fresh[i]
            if not current.get("error"):
                continue
            items = list(current.get("homeworks") or [])
            seen = {_item_key(it) for it in items}
            old = [dict(it, observed_at=it.get("observed_at") or stamp)
                   for it in course.get("homeworks") or [] if _item_key(it) not in seen]
            if old:
                items.extend(old)
                fresh[i] = dict(current, homeworks=items, stats=hwparser.summarize(items),
                                cached_at=stamp, updated_at=stamp, from_cache=True)
        elif result.get("quick_update"):
            kept.append(dict(course, updated_at=stamp))
        else:
            kept.append(dict(course, updated_at=stamp, from_cache=True, cached_at=stamp))

    merged = fresh + kept
    all_items: list[dict[str, Any]] = []
    for course in merged:
        all_items.extend(course.get("homeworks") or [])

    prev_summary = result.get("summary") or {}
    overall = hwparser.summarize(all_items)
    overall["courses_total"] = max(len(merged), prev_summary.get("courses_total", 0))
    overall["courses_scanned"] = len(fresh)
    overall["courses_cached"] = sum(bool(c.get("from_cache")) for c in merged)
    overall["courses_skipped"] = prev_summary.get("courses_skipped", 0)
    overall["elapsed_sec"] = prev_summary.get("elapsed_sec")

    merged_result = dict(result)
    merged_result["courses"] = merged
    merged_result["summary"] = overall
    if result.get("quick_update"):
        merged_result["scanned_at"] = previous.get("scanned_at") or result["scanned_at"]
        merged_result["updated_at"] = result["scanned_at"]
        for key in ("aborted_reason", "aborted_at", "cancelled"):
            if key in previous and key not in merged_result:
                merged_result[key] = previous[key]
    _log(f"本次更新 {len(fresh)} 门课，另有 {len(kept)} 门课保留上次记录。")
    return merged_result
