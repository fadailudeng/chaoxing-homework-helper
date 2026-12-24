"""检查本地页面、服务接口和错误页的返回结果。"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.stdout.reconfigure(encoding="utf-8")

import server  # noqa: E402

ok = True


def check(label: str, cond: bool, detail: str = "") -> None:
    global ok
    ok = ok and cond
    print(f"[{'PASS' if cond else 'FAIL'}] {label}" + (f"  {detail}" if detail else ""), flush=True)


def get(url: str):
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.status, resp.read()


def main() -> int:
    port = server.serve(0, open_window=False, block=False)
    base = f"http://127.0.0.1:{port}"
    print(f"服务已启动于 {base}\n", flush=True)

    status, body = get(f"{base}/api/state")
    state = json.loads(body.decode("utf-8"))
    check("GET /api/state", status == 200 and "phase" in state and "log" in state,
          f"phase={state.get('phase')} running={state.get('running')}")
    # 桌面入口用这个值识别运行中的版本。
    check("GET /api/state 带代码指纹", bool(state.get("fingerprint")),
          str(state.get("fingerprint")))

    status, body = get(f"{base}/")
    html = body.decode("utf-8")
    check("GET / 返回界面页面", status == 200 and "学习通作业助手" in html,
          f"{len(html)} 字节")

    status, body = get(f"{base}/icon.png")
    check("GET /icon.png 返回图标", status == 200 and body[:8] == b"\x89PNG\r\n\x1a\n",
          f"{len(body)} 字节")

    status, body = get(f"{base}/icon.ico")
    check("GET /icon.ico 返回图标", status == 200 and len(body) > 1000, f"{len(body)} 字节")

    status, body = get(f"{base}/tasks")
    thtml = body.decode("utf-8")
    check("GET /tasks 返回题目页", status == 200 and "读取待办题目" in thtml,
          f"{len(thtml)} 字节")
    for asset in ("/app.css", "/board.js", "/desktop.js", "/questions.js", "/common.js"):
        code, script = get(base + asset)
        check(asset + " 可读取", code == 200 and len(script) > 300)
    thtml += get(base + "/questions.js")[1].decode("utf-8")

    status, body = get(f"{base}/api/tasks")
    idx = json.loads(body.decode("utf-8"))
    cand = idx.get("candidates") or {}
    check("GET /api/tasks", status == 200 and "candidates" in idx and "speeds" in idx,
          f"待办={cand.get('pending')} 已过期={cand.get('expired')}")

    status, body = get(f"{base}/api/tasks/state")
    tstate = json.loads(body.decode("utf-8"))
    check("GET /api/tasks/state", status == 200 and "phase" in tstate and "log" in tstate,
          f"phase={tstate.get('phase')} running={tstate.get('running')}")

    for aid, name in (("deepseek", "DeepSeek"), ("qianwen", "千问"), ("glm", "智谱清言")):
        check(f"题目本提供外部网站链接：{name}", f'data-ai="{aid}"' in thtml, aid)
    check("题目页写明复制范围与用途", "复制题目时会省略作业链接" in thtml, "")
    check("题目页写明由学生在学习通作答和提交", "作答和提交请在学习通完成" in thtml)
    check("题目页有「复制这份作业的 Markdown」", "复制这份作业的 Markdown" in thtml, "")
    check("题目页有「复制本题 Markdown」", "复制本题 Markdown" in thtml, "")
    check("题目页没有多余的打包按钮",
          all(b not in thtml for b in ("pkSend", "pkCopy", "pkDownload", "pkSave")), "")

    status, body = get(f"{base}/api/ai-sites")
    sites = json.loads(body.decode("utf-8"))
    check("GET /api/ai-sites 返回三个 AI 站点",
          status == 200 and set(sites) == {"deepseek", "qianwen", "glm"},
          "、".join(v["label"] for v in sites.values()))

    # 仅查询验证状态，避免打开浏览器。
    status, body = get(f"{base}/api/unblock/state")
    ustate = json.loads(body.decode("utf-8"))
    check("GET /api/unblock/state", status == 200 and "phase" in ustate and "log" in ustate,
          f"phase={ustate.get('phase')} running={ustate.get('running')}")

    check("界面顶栏有「清理缓存」按钮", 'id="btnClean"' in html, "btnClean")
    check("清理弹窗结构在界面上", 'id="cleaner"' in html and 'id="clGo"' in html, "")

    # 预览清理范围，实际清理在临时目录中单独测试。
    status, body = get(f"{base}/api/clean/survey")
    survey = json.loads(body.decode("utf-8"))
    check("GET /api/clean/survey", status == 200 and "items" in survey
          and "protected" in survey and "total_mb" in survey,
          f"可清 {survey.get('total_mb')} MB，{len(survey.get('items') or [])} 项")

    keep_paths = " ".join(p["path"] for p in (survey.get("protected") or []))
    for need, why in (
        ("browser_profile", "登录态"),
        ("login_state.json", "登录态快照"),
        ("homework.json", "扫描结果"),
        ("tasks.json", "题目索引"),
    ):
        check(f"清理保护清单含 {why}", need in keep_paths, need)

    safe_paths = " ".join(it["path"] for it in (survey.get("items") or []))
    check("默认保留调试文件", "raw_html" not in safe_paths, "")

    status, body = get(f"{base}/api/clean/survey?optional=1")
    full = json.loads(body.decode("utf-8"))
    full_paths = " ".join(it["path"] for it in (full.get("items") or []))
    check("可选清理包含调试文件", "raw_html" in full_paths, "")
    check("可选清理仍保留作业备份", "homework_backup" not in full_paths, "")

    # 拒绝未配置的外部站点。
    req = urllib.request.Request(
        f"{base}/api/open-url",
        data=json.dumps({"url": "https://example.com/evil"}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Origin": base}, method="POST")
    with urllib.request.urlopen(req, timeout=5) as resp:
        blocked = json.loads(resp.read().decode("utf-8"))
    check("POST /api/open-url 拒绝白名单外的地址", blocked.get("ok") is False,
          str(blocked.get("error"))[:60])

    # Edge 应用窗口没有后退按钮，需要页面内的返回链接。
    try:
        get(f"{base}/no-such-page")
        check("未知路径返回 404 页", False, "未返回预期的 404")
    except Exception as exc:
        code = getattr(exc, "code", None)
        page = ""
        try:
            page = exc.read().decode("utf-8")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
        check("未知路径提供返回看板的入口",
              code == 404 and "回作业看板" in page and "关闭本窗口" in page,
              f"HTTP {code}，{len(page)} 字节")

    try:
        get(f"{base}/tasks/no-such-page")
        check("未知的题目路径返回 404", False, "未返回预期的 404")
    except Exception as exc:
        page = ""
        try:
            page = exc.read().decode("utf-8")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
        check("题目本的错误页提供恢复方法",
              "重新打开题目本" in page and "重启助手" in page and "回作业看板" in page, f"{len(page)} 字节")

    check("重复启动复用同一端口", server.serve(port, open_window=False, block=False) == port)

    print("\n" + ("全部通过" if ok else "存在失败项"), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
