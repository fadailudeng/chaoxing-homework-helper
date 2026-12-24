@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
call "find_python.bat"
if errorlevel 1 exit /b 1
"%XXT_PYTHON%" -X utf8 "src\main.py" unblock %*
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
exit /b %rc%
