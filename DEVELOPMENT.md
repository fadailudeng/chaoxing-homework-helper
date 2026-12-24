# 本地开发

使用 Windows、Microsoft Edge 和 Python 3.10 或更高版本。以下命令在仓库根目录的 PowerShell 中运行。

```powershell
py -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python src\app.py
```

双击 `启动界面.bat` 会优先打开同目录的 EXE。修改代码后用上面的命令启动，避免打开旧的打包版本。命令行用法见 `& $python src\main.py --help`。

## 文件位置

- `src/app.py` 启动本机服务，`src/server.py` 处理页面和接口，`src/xxt_jobs.py` 管理登录、同步和作业窗口。
- `src/scanner.py` 和 `src/parser.py` 读取作业列表。`src/tasks.py` 和 `src/task_parser.py` 负责题目和 Markdown 导出。
- `web/board.js` 同时用于桌面看板和离线页面。`web/desktop.js` 处理同步、选课和设置。`web/questions.js` 负责题目本。

只想调试显示效果，可直接双击 [示例看板](web/界面预览（假数据）.html)。页面只使用内置的示例课程。

## 测试

```powershell
& $python -m unittest discover -s tests -p "test_*.py"
& $python tests\smoke_server.py
& $python tests\check_js.py
& $python tests\student_flow.py
& $python tests\student_session.py
& $python tests\preview_dashboard.py
```

脚本语法检查需要 Node.js。界面测试使用本机 Edge 和模拟数据。没有本地网页样本时，部分解析测试会跳过。截图由 `tests\preview_ui.py` 生成，使用前先确认画面中没有个人信息。

## 打包

```powershell
& $python -m pip install "pyinstaller>=6.11,<7"
& $python tools\build_student.py --check
& $python tests\student_package.py
```

程序版本写在 `src/config.py`。打包结果在 `dist\学习通作业助手.exe`。发布时把单文件版作为 GitHub Release 附件上传，文件名用 `XXT-Homework-Helper.exe`，以便首页下载链接继续生效。

## 数据与发布

测试不同账号时可把 `XXT_HOME` 指向独立目录。设置 `XXT_DEBUG_HTML=1` 后，调试用的网页会保存在 `debug/raw_html`。测试结束后请关闭此选项。

`data`、`debug`、`web/作业看板.html` 和登录快照可能含有个人信息或作业链接。提交前在 Git Bash 中运行 `bash tools/pre_publish_check.sh` 检查暂存区，再核对 `git diff --cached` 和图片内容。检查脚本只识别常见格式。
