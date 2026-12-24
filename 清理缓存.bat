@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
call "find_python.bat"
if errorlevel 1 exit /b 1
set "OPT="
if /i "%~1"=="full" set "OPT=--optional"
"%XXT_PYTHON%" -X utf8 "src\cleanup_cli.py" run %OPT%
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
exit /b %rc%
