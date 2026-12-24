"""检查桌面入口能否识别并替换空闲的旧版服务。"""
from __future__ import annotations

import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.stdout.reconfigure(encoding="utf-8")

import server  # noqa: E402

ok = True


def check(label: str, cond: bool, detail: str = "") -> None:
    global ok
    ok = ok and cond
    print(f"[{'PASS' if cond else 'FAIL'}] {label}" + (f"  {detail}" if detail else ""), flush=True)


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def main() -> int:
    port = free_port()
    inline = (
        f"import sys; sys.path.insert(0, {str(ROOT / 'src')!r}); "
        f"import server; server.serve({port}, open_window=False, block=True)"
    )

    check("code_fingerprint 是 16 位十六进制", len(server._FINGERPRINT) == 16,
          server._FINGERPRINT)
    check("复用同版本的服务",
          server._should_take_over({"fingerprint": server._FINGERPRINT}) is False)
    check("允许替换空闲的旧版本",
          server._should_take_over({"fingerprint": "0" * 16}) is True)
    check("旧版本仍在执行任务时继续使用",
          server._should_take_over({"fingerprint": "0" * 16, "running": True}) is False)
    check("没有旧服务时直接启动", server._should_take_over(None) is False)

    proc = subprocess.Popen(
        [sys.executable, "-c", inline],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
    )
    info = None
    for _ in range(60):
        time.sleep(0.5)
        info = server._running_info(port)
        if info:
            break
    if not info:
        check("启动旧服务", False, "服务未启动，检查中止")
        proc.kill()
        return 1
    check("读取旧服务的代码指纹", True, f"fingerprint={info.get('fingerprint')}")
    check("复用相同版本", server._should_take_over(info) is False)

    real = server._FINGERPRINT
    server._FINGERPRINT = "f" * 16
    check("检测到版本更新", server._should_take_over(info) is True)

    t0 = time.time()
    stopped = server._stop_running(port)
    check("请求旧服务退出", stopped, f"耗时 {time.time() - t0:.1f} 秒")
    # 端口释放后，旧进程可能仍在等待 HTTP 响应发送完毕。
    for _ in range(40):
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    check("确认旧进程已结束", proc.poll() is not None, f"退出码 {proc.poll()}")
    check("端口已释放", server._already_running(port) is False)
    server._FINGERPRINT = real

    if proc.poll() is None:
        proc.kill()

    print()
    print("全部通过" if ok else "存在失败项")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
