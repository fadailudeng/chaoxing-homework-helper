"""学生点击发送后，在独立的 Edge 窗口中打开选定的聊天网站。"""
from __future__ import annotations

import re
import threading
import time
from contextlib import suppress
from urllib.parse import urlsplit

import browser
import config
from drafts import DraftError, MAX_TEXT

SITES = {
    "deepseek": {"label": "DeepSeek", "url": "https://chat.deepseek.com/"},
    "qianwen": {"label": "千问", "url": "https://www.qianwen.com/"},
    "glm": {"label": "智谱清言", "url": "https://chatglm.cn/"},
}
_lock = threading.RLock()
_current = None
_INPUT = """() => {
  const candidates = [...document.querySelectorAll(
    'textarea, [contenteditable=true][role=textbox], .ProseMirror[contenteditable=true], [contenteditable=true][data-placeholder]'
  )].filter(el => {
    const rect=el.getBoundingClientRect();
    const desc=[el.id, el.placeholder, el.getAttribute('aria-label'), el.getAttribute('data-placeholder'),
                el.className, el.parentElement?.getAttribute('data-placeholder')].join(' ');
    return !el.disabled && !el.readOnly && rect.width>90 && rect.height>8 &&
      getComputedStyle(el).visibility==='visible' &&
      !el.closest('[role=dialog], [aria-hidden=true]') &&
      !/搜索|search|验证码|手机号|password|登录|用户名/i.test(desc) &&
      /消息|问|输入|对话|给.*发送|message|ask|chat|prompt|deepseek|qianwen|清言|ProseMirror/i.test(desc);
  });
  return candidates.length===1 ? candidates[0] : null;
}"""
_REPLY = r"""code => {
  const items=document.querySelectorAll(
    '[data-message-author-role=assistant], .ds-markdown, .markdown-body, [class*="markdown"], [class*="Markdown"], [class*="answer-content"]'
  );
  const start=new RegExp('[【\\[]\\s*作业码\\s*[:： ]?\\s*'+code+'\\s*[】\\]]','i');
  for (let i=items.length-1; i>=0; i--) {
    const el=items[i];
    if (!el.getClientRects().length || el.closest('[contenteditable=true],[data-message-author-role=user]')) continue;
    const text=el.innerText||'';
    const at=text.search(start);
    if (at<0) continue;
    const answer=text.slice(at);
    const end=answer.match(/(?:^|\s)(?:\*\*)?[【\[]结束[】\]](?:\*\*)?(?=\s|$)/m);
    if (end && /[【\[]Q\s*\d+[】\]]/i.test(answer.slice(0,end.index))) {
      return answer.slice(0,end.index+end[0].length);
    }
  }
  return '';
}"""


def _origin(url):
    p = urlsplit(url)
    return p.scheme, p.netloc


def _on_home(url, home):
    p = urlsplit(url)
    return (_origin(url) == _origin(home) and p.path.rstrip("/") in ("", "/chat", "/main", "/a/chat")
            and not p.query and not p.fragment)


def _input_text(element):
    return element.evaluate("el => 'value' in el ? el.value : el.innerText").strip()


class Chat:
    def __init__(self, key, provider, sheet):
        self.key, self.provider, self.sheet = key, provider, sheet
        self.cancelled = threading.Event()
        self.phase, self.message = "opening", "正在打开聊天窗口…"
        self.reply = ""
        self.seen = time.monotonic()
        self.finished = False

    def update(self, phase, message, reply=""):
        with _lock:
            self.phase, self.message, self.reply = phase, message, reply

    def live(self):
        return not self.cancelled.is_set() and time.monotonic() - self.seen < 50

    def converse(self, page, home, prompt, *, timeout=240):
        deadline = time.monotonic() + timeout
        page.goto(home, wait_until="domcontentloaded", timeout=30000)
        self.update("waiting", "请在弹出的 AI 窗口登录，出现空白对话框后会自动发送一次。")
        sent = False
        while self.live() and not page.is_closed() and time.monotonic() < deadline:
            page.wait_for_timeout(500)
            if not sent:
                if not _on_home(page.url, home):
                    continue
                handle = page.evaluate_handle(_INPUT)
                try:
                    editor = handle.as_element()
                    if not editor:
                        continue
                    if _input_text(editor):
                        self.update("manual", "输入框中已有文字，未自动发送。你可以用复制功能自行提问。")
                        break
                    if not self.live() or not _on_home(page.url, home):
                        return
                    editor.fill(prompt, timeout=4000)
                    normalized = lambda t: re.sub(r"\s+", "", t)
                    if normalized(_input_text(editor)) != normalized(prompt):
                        self.update("manual", "请在聊天窗口检查题目后手动发送，再把回复粘贴回来。")
                        break
                    if not self.live() or not _on_home(page.url, home):
                        return
                    # 只在确认过的聊天输入框按一次回车，不向作业页传递按键。
                    editor.press("Enter", timeout=3500)
                    sent = True
                    deadline = time.monotonic() + timeout
                    self.update("reading", "正在等回复。如果文字仍在输入框里，请在聊天窗口手动发送。")
                finally:
                    with suppress(Exception):
                        handle.dispose()
            elif _origin(page.url) != _origin(home):
                break
            else:
                text = page.evaluate(_REPLY, self.sheet.code)
                if text and len(text) <= MAX_TEXT:
                    try:
                        self.sheet.preview(text)
                    except DraftError:
                        continue
                    self.update("ready", "已收到回复，核对后再填入。", text)
                    return
        if not self.live():
            return
        if self.phase != "manual":
            self.update("manual", "未能自动读取完整回复。可以复制题目提问，再把回复粘贴回来。")
        while self.live() and not page.is_closed():
            page.wait_for_timeout(800)

    def run(self):
        try:
            home = SITES[self.provider]["url"]
            profile = config.DATA_DIR / "ai_profiles" / self.provider
            with browser.open_context(headless=False, manual=True, profile_dir=profile) as ctx:
                self.converse(browser.first_page(ctx), home, self.sheet.prompt())
        except Exception:
            if not self.cancelled.is_set() and self.phase != "ready":
                self.update("error", "聊天窗口已关闭或暂时无法使用。请复制题目后手动提问。")
        finally:
            with _lock:
                if self.cancelled.is_set():
                    self.update("cancelled", "已停止自动提问。")
                elif self.phase not in ("ready", "error"):
                    self.update("error", "自动提问已结束。仍可把回复粘贴到这里。")
                self.finished = True
                self.sheet = None


def start(payload, sheet):
    global _current
    provider, key = payload.get("provider"), payload.get("request_id")
    if not isinstance(provider, str) or provider not in SITES:
        raise DraftError("请选择支持的聊天网站。")
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f-]{32,36}", key):
        raise DraftError("请重新打开草稿。")
    sheet.prompt()
    with _lock:
        if _current is not None and not _current.finished:
            raise DraftError("已有聊天窗口在处理，请先完成或停止上次提问。")
        chat = Chat(key, provider, sheet)
        _current = chat
        try:
            threading.Thread(target=chat.run, daemon=True, name="xxt-web-ai").start()
        except Exception:
            _current = None
            raise DraftError("未能打开聊天窗口。") from None
        return {"ok": True}


def status(payload, stop=False):
    with _lock:
        chat = _current
        if not chat or chat.key != payload.get("request_id"):
            raise DraftError("这次提问已结束，请重新打开草稿。")
        chat.seen = time.monotonic()
        if stop:
            chat.cancelled.set()
            chat.reply = ""
        return {"ok": True, "phase": chat.phase, "message": chat.message, "reply": chat.reply,
                "finished": chat.finished}
