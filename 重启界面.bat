@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
for %%f in ("学习通作业助手.exe" "XXT-Homework-Helper.exe") do (
  if exist "%%~f" (
    start "" ".\%%~f" --restart
    exit /b 0
  )
)
call "find_python.bat"
if errorlevel 1 exit /b 1
start "" "%XXT_PYTHONW%" "src\app.py" --restart
