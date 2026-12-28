"""将单文件版复制到独立目录，在没有 Python 环境的搜索路径下运行。"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
sys.stdout.reconfigure(encoding="utf-8")


def http(url, shutdown=False):
    req=urllib.request.Request(url)
    if shutdown:
        req=urllib.request.Request(url,data=b"{}",headers={"X-XXT-Client":"launcher"})
    with urllib.request.urlopen(req,timeout=2) as resp:
        return resp.read()


def verify(exe, folder):
    from playwright.sync_api import sync_playwright
    from preview_ui import preview_data
    exe=Path(shutil.copy2(exe,folder))
    local=folder/"模拟用户"
    app=local/"XXT-Homework-Helper"
    env=dict(os.environ,LOCALAPPDATA=str(local),XXT_NO_WINDOW="1")
    for name in ("XXT_HOME","PYTHONHOME","PYTHONPATH","XXT_PYTHON","XXT_PYTHONW"):
        env.pop(name,None)
    env["PATH"]=os.pathsep.join([os.environ["SystemRoot"],str(Path(os.environ["SystemRoot"])/"System32")])
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    env["XXT_PORT"]=str(port)
    base="http://127.0.0.1:"+str(port)
    flags=subprocess.CREATE_NO_WINDOW
    args=dict(env=env,cwd=folder,creationflags=flags)
    subprocess.run([str(exe),"--check-package"],check=True,timeout=120,**args)
    log=app/"data"/"app.log"
    assert log.is_file() and "离线检查通过" in log.read_text("utf8")
    print("PASS exe 单文件自检，独立用户目录、界面、解析和 Edge 驱动")
    with sync_playwright() as pw:
        edge=pw.chromium.launch(channel="msedge",headless=True)
        page=edge.new_page(viewport={"width":1020,"height":740})
        page.set_default_timeout(10000)
        page.add_init_script("Object.defineProperty(navigator, 'clipboard', {value: {writeText:async v=>window.copied=v}})")
        errors=[]
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.on("console",lambda msg:errors.append(msg.text) if msg.type=="error" else None)
        page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(base+"/")
                   else route.abort())
        try:
            for mode in ["first","cache","draft"]:
                if mode=="cache":
                    (app/"data"/"homework.json").write_text(json.dumps(preview_data()),encoding="utf8")
                if mode=="draft":
                    from draft_sample import fixture, response
                    data, saved, _=fixture()
                    (app/"data"/"homework.json").write_text(json.dumps(data),encoding="utf8")
                    (app/"data"/"tasks.json").write_text(json.dumps(saved),encoding="utf8")
                proc=subprocess.Popen([str(exe)],**args)
                loaded=False
                try:
                    deadline=time.monotonic()+70
                    while time.monotonic()<deadline and proc.poll() is None:
                        try:
                            data=json.loads(http(base+"/api/state"))
                            loaded=True
                            break
                        except OSError:
                            time.sleep(.2)
                    assert loaded, log.read_text("utf8")[-600:] if log.exists() else "进程未启动"
                    assert (app/"data"/"browser_profile").exists()
                    assert not data["busy"] and not data["auto_due"]
                    page.goto(base+"/?startup=1")
                    if mode=="first":
                        assert data["data"] is None
                        page.locator("#begin").wait_for()
                        assert not (app/"data"/"login_state.json").exists()
                        print("PASS 首次打开无个人数据，保留一个登录入口")
                    elif mode=="draft":
                        import re
                        page.click("#btnTasks")
                        page.click('[data-copy="all"]')
                        text=page.evaluate("window.copied")
                        assert text.index("【Q10】") < text.index("请逐题回答")
                        page.click("[data-draft]")
                        page.locator("#draftCopy:enabled").wait_for()
                        code=re.search(r"【作业码 ([A-F0-9]{8})】",page.input_value("#draftPrompt"))[1]
                        assert text.endswith(f"【作业码 {code}】")
                        assert page.input_value("#draftPrompt").endswith(f"【作业码 {code}】")
                        page.fill("#draftReply",response(code))
                        page.locator("#draftApply:enabled").wait_for()
                        assert page.locator(".draft-item input:checked").count()==9
                        assert not json.loads(http(base+"/api/state"))["busy"]
                        print("PASS EXE 草稿预览、回复匹配与手动填入前的等待状态")
                    else:
                        page.locator(".item").first.wait_for()
                        assert page.locator(".item").count()==5
                        page.click("#btnTasks")
                        page.locator("#go").wait_for()
                        page.get_by_text("还没保存题目").wait_for()
                        page.click("#homeNav")
                        page.locator(".item").first.wait_for()
                        before=data["revision"]
                        subprocess.run([str(exe)],check=True,timeout=60,**args)
                        assert json.loads(http(base+"/api/state"))["revision"]==before
                        print("PASS 重新打开读取模拟缓存，题目页往返，重复启动复用同一服务")
                    page.goto("about:blank")
                    assert not errors,errors
                finally:
                    if loaded and proc.poll() is None:
                        assert json.loads(http(base+"/api/shutdown",True))["ok"]
                    if not loaded and proc.poll() is None:
                        proc.terminate()
                    proc.wait(timeout=30)
                    if loaded:
                        assert proc.returncode==0
        finally:
            edge.close()
    assert not (folder/"data").exists()
    assert not list(folder.glob("*.json"))
    print("PASS 关闭后服务退出，EXE 旁没有生成任何个人文件")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("exe",nargs="?",type=Path,default=ROOT/"dist"/"学习通作业助手.exe")
    with tempfile.TemporaryDirectory(prefix="_xxt 单文件 ") as tmp:
        verify(p.parse_args().exe.resolve(),Path(tmp))
