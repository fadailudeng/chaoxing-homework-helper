"""管理 Edge 会话和本机登录记录。"""
from __future__ import annotations

import json
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from playwright.sync_api import BrowserContext, sync_playwright

import config

try:
    import msvcrt
except ImportError:  # pragma: no cover - 非 Windows
    msvcrt = None  # type: ignore[assignment]

_BUSY_SIGNS = ("ProcessSingleton", "SingletonLock", "already in use", "exitCode=21")


def _launch_kwargs(headless: bool, profile_dir: Path, *, manual: bool) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "user_data_dir": str(profile_dir),
        "headless": headless,
        "chromium_sandbox": True,
        "viewport": {"width": 1380, "height": 900},
        "locale": "zh-CN",
        "timezone_id": "Asia/Shanghai",
        "args": [
            "--no-first-run",
            "--no-default-browser-check",
        ],
    }
    if manual:
        del kwargs["viewport"]
        if not headless:
            kwargs["no_viewport"] = True
    if config.BROWSER_CHANNEL:
        kwargs["channel"] = config.BROWSER_CHANNEL
    return kwargs


def _explain(exc: Exception) -> str:
    text = f"{type(exc).__name__}: {exc}"
    if any(sign in text for sign in _BUSY_SIGNS):
        return "浏览器的用户数据目录正在使用中。请关掉助手打开的学习通窗口，稍后再试。"
    return "浏览器启动失败。请确认 Microsoft Edge 能正常打开。" if config.BROWSER_CHANNEL == "msedge" else "浏览器启动失败。请检查 XXT_BROWSER 设置。"


@contextmanager
def open_context(
    headless: bool | None = None,
    profile_dir: Path | str | None = None,
    *,
    manual: bool = False,
    restore: bool = True,
) -> Iterator[BrowserContext]:
    """默认使用学习通专用目录。预览和测试可指定独立目录。"""
    config.ensure_dirs()
    if headless is None:
        headless = config.HEADLESS_SCAN

    profile = Path(profile_dir) if profile_dir else config.BROWSER_PROFILE_DIR
    profile.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        ctx = None
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                ctx = p.chromium.launch_persistent_context(**_launch_kwargs(headless, profile, manual=manual))
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if any(sign in f"{exc}" for sign in _BUSY_SIGNS) and attempt < 2:
                    time.sleep(2)  # 上一进程可能还没释放目录锁。
                    continue
                raise RuntimeError(_explain(exc)) from exc
        if ctx is None:
            raise RuntimeError(_explain(last_exc or RuntimeError("未知错误")))

        if restore and profile.resolve() == config.BROWSER_PROFILE_DIR.resolve():
            restore_login_state(ctx)
        try:
            yield ctx
        finally:
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass


def first_page(ctx: BrowserContext):
    """复用已有标签页。"""
    return ctx.pages[0] if ctx.pages else ctx.new_page()


def preview_profile() -> Path:
    """返回预览专用的浏览器目录。"""
    return config.DEBUG_DIR / "preview_profile"


def save_login_state(ctx: BrowserContext) -> bool:
    """在浏览器退出前保存登录记录，避免意外中断丢失会话。"""
    try:
        state = ctx.storage_state()
        config.write_json(config.STATE_JSON, state, indent=None)
        return True
    except Exception:  # noqa: BLE001
        return False


def restore_login_state(ctx: BrowserContext) -> int:
    """只补回浏览器退出后丢失的会话项，已有登录优先。"""
    if not config.STATE_JSON.exists():
        return 0
    try:
        state = json.loads(config.STATE_JSON.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return 0
    try:
        current = ctx.cookies()
        def key(cookie):
            return (cookie["name"], cookie["domain"].lower(), cookie.get("path", "/"),
                    cookie.get("partitionKey"))

        now = time.time()
        available = {key(c): c for c in current}
        saved = [c for c in state.get("cookies", []) if c.get("expires", -1) <= 0
                 or c["expires"] > now]
        # 切换账号后不能把上一个账号的会话混进来。
        for c in saved:
            matching = available.get(key(c))
            if (matching and c["name"].lower() in {"uid", "_uid", "fid", "uf", "vc3"}
                    and matching["value"] != c["value"]):
                return 0
        missing = [c for c in saved if key(c) not in available]
        if missing:
            ctx.add_cookies(missing)
        return len(missing)
    except Exception:  # noqa: BLE001
        return 0


@contextmanager
def single_instance() -> Iterator[None]:
    """用文件锁阻止两个进程同时修改登录目录。"""
    config.ensure_dirs()
    handle = open(config.LOCK_FILE, "w")
    locked = False
    try:
        if msvcrt is not None:
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                locked = True
            except OSError as exc:
                handle.close()
                raise RuntimeError("助手已经在运行。请先关闭现有窗口。") from exc
        yield
    finally:
        if locked:
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[union-attr]
            except Exception:  # noqa: BLE001
                pass
        try:
            handle.close()
        except Exception:  # noqa: BLE001
            pass
