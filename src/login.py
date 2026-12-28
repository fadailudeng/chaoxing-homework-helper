"""从当前 Edge 会话确认课程列表，兼容登录后跳转和新标签页。"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager, suppress
from urllib.parse import urlsplit

import browser
import config
import scanner

_recheck = threading.Event()
_waiting = threading.Event()


def recheck():
    if not _waiting.is_set():
        return False
    _recheck.set()
    return True


def _course_url(raw):
    if not isinstance(raw, str):
        return False
    target = urlsplit(config.COURSE_LIST_API)
    url = urlsplit(raw)
    return (url.scheme, url.netloc, url.path) == (target.scheme, target.netloc, target.path)


def _portal(page):
    """个人中心的可见标记只用于调整提示。同步仍须拿到有效的课程响应。"""
    try:
        home = urlsplit(config.HOME_URL)
        url = urlsplit(page.url)
        if (url.scheme, url.netloc) != (home.scheme, home.netloc):
            return False
        return page.evaluate("""() => {
          const text = document.body?.innerText || '';
          return /退出登录|退出登陆|个人空间|我的课程/.test(text) ||
            !!document.querySelector('a[href*="logout"], iframe#frame_content');
        }""") is True
    except Exception:
        return False


@contextmanager
def _responses(ctx):
    # 个人中心可能自己加载课程，直接复用对应响应。
    pending = []

    def collect(response):
        if _course_url(response.url) and response.status == 200:
            pending[:] = [response]

    ctx.on("response", collect)
    try:
        yield pending
    finally:
        with suppress(Exception):
            ctx.remove_listener("response", collect)


def _observed(pending):
    if pending:
        try:
            return scanner.parse_course_response(pending.pop())
        except (scanner.AccessPaused, scanner.VerificationRequired):
            raise
        except Exception:
            pass
    return None


def _native_courses(ctx):
    """用同一会话的真实标签页检查课程，避免把请求客户端的登录失败当作扫码失败。"""
    tab = None
    try:
        tab = ctx.new_page()
        response = tab.goto(scanner.course_list_url(), wait_until="domcontentloaded",
                            timeout=config.REQUEST_TIMEOUT_MS)
        if response and _course_url(response.url):
            return scanner.parse_course_response(response)
    except (scanner.AccessPaused, scanner.VerificationRequired):
        raise
    except Exception:
        pass
    finally:
        if tab is not None:
            with suppress(Exception):
                tab.close()
    return None


def resume(ctx):
    """有浏览器会话时，先在后台完成一次个人中心跳转，再决定是否需要扫码。"""
    if not any(ctx.cookies([config.HOME_URL, config.COURSE_LIST_API])):
        return None
    with _responses(ctx) as pending:
        page = browser.first_page(ctx)
        try:
            response = page.goto(config.HOME_URL, wait_until="domcontentloaded",
                                 timeout=config.REQUEST_TIMEOUT_MS)
            if response and isinstance(response.status, int) and response.status == 429:
                scanner.check_response(response.status)
            page.wait_for_timeout(550)
        except scanner.AccessPaused:
            raise
        except Exception:
            return None
        courses = _observed(pending)
        if courses is not None:
            return courses
        try:
            return scanner.fetch_course_list(ctx)
        except scanner.LoginRequired:
            return _native_courses(ctx) if _portal(page) else None


def wait(ctx, update, cancelled, timeout_sec=900):
    page = browser.first_page(ctx)
    deadline = time.monotonic() + timeout_sec
    _recheck.clear()
    _waiting.set()
    try:
        with _responses(ctx) as pending:
            if not _portal(page):
                try:
                    response = page.goto(config.HOME_URL, timeout=config.REQUEST_TIMEOUT_MS,
                                         wait_until="domcontentloaded")
                    if response and isinstance(response.status, int) and response.status == 429:
                        scanner.check_response(429)
                except scanner.AccessPaused:
                    raise
                except Exception:
                    if not ctx.pages:
                        raise scanner.LoginRequired("登录窗口已关闭，请重新同步。") from None
            with suppress(Exception):
                page.bring_to_front()
            next_probe = 0
            native_after = 0
            confirmed = 0
            while time.monotonic() < deadline:
                if cancelled():
                    raise scanner.LoginRequired("已取消登录，可随时重新同步。")
                pages = [p for p in ctx.pages if not p.is_closed()]
                if not pages:
                    raise scanner.LoginRequired("登录窗口已关闭，点同步即可重试。")
                page = pages[-1]
                courses = _observed(pending)
                if courses is not None:
                    return courses
                now = time.monotonic()
                force = _recheck.is_set()
                if force or now >= next_probe:
                    _recheck.clear()
                    signed = any(_portal(p) for p in pages)
                    if signed:
                        confirmed = confirmed or now
                        update("学习通已登录，正在读取课程，无需退出账号。")
                    else:
                        confirmed = 0
                        update("请在学习通窗口登录，登录后会自动继续。")
                    try:
                        return scanner.fetch_course_list(ctx)
                    except scanner.LoginRequired:
                        pass
                    if (signed or force) and now >= native_after:
                        courses = _native_courses(ctx)
                        if courses is not None:
                            return courses
                        native_after = time.monotonic() + 10
                        with suppress(Exception):
                            page.bring_to_front()
                    if confirmed and now - confirmed >= 35:
                        raise scanner.LoginRequired("学习通已登录，但课程列表暂时无法读取。请稍后同步，无需退出账号。")
                    next_probe = time.monotonic() + (4 if signed else 2)
                try:
                    page.wait_for_timeout(300)
                except Exception:
                    if not ctx.pages:
                        raise scanner.LoginRequired("登录窗口已关闭，请重新同步。") from None
    finally:
        _waiting.clear()
        _recheck.clear()
    raise scanner.LoginRequired("登录等待超时，请重新同步。")
