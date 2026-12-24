@echo off
set "XXT_FOUND="
if defined XXT_PYTHON call :probe "%XXT_PYTHON%"
if defined XXT_PYTHONW call :probe "%XXT_PYTHONW%"
if defined XXT_VENV (
  call :probe "%XXT_VENV%\Scripts\python.exe"
  call :probe "%XXT_VENV%\python.exe"
  call :probe "%XXT_VENV%"
)
call :probe "%~dp0.venv\Scripts\python.exe"
if defined VIRTUAL_ENV call :probe "%VIRTUAL_ENV%\Scripts\python.exe"
if defined CONDA_PREFIX call :probe "%CONDA_PREFIX%\python.exe"
set "XXT_LAST="
if exist "%~dp0.pyfound" set /p XXT_LAST=<"%~dp0.pyfound"
if defined XXT_LAST call :probe "%XXT_LAST%"
for %%p in (py.exe python.exe) do (
  if not defined XXT_FOUND for /f "delims=" %%q in ('where.exe %%p 2^>nul') do (
    if /i not "%%~dpq"=="%LOCALAPPDATA%\Microsoft\WindowsApps\" call :probe "%%~q"
  )
)
if not defined XXT_FOUND for %%v in (314 313 312 311 310) do (
  call :probe "%LOCALAPPDATA%\Programs\Python\Python%%v\python.exe"
  call :probe "C:\Python%%v\python.exe"
  call :probe "%ProgramFiles%\Python%%v\python.exe"
)
if not defined XXT_FOUND (
  echo Python 3.10+ is required for the source version.
  echo   py -m pip install -r requirements.txt
  echo Windows download: https://github.com/fadailudeng/chaoxing-homework-helper/releases/latest/download/XXT-Homework-Helper.exe
  pause
  exit /b 1
)
set "XXT_PYTHON=%XXT_FOUND%"
for %%I in ("%XXT_FOUND%") do set "XXT_PYTHONW=%%~dpIpythonw.exe"
if not exist "%XXT_PYTHONW%" set "XXT_PYTHONW=%XXT_PYTHON%"
exit /b 0

:probe
if defined XXT_FOUND exit /b 0
if not exist "%~1" exit /b 0
if /i not "%~x1"==".exe" exit /b 0
if /i "%~nx1"=="pythonw.exe" (
  if exist "%~dp1python.exe" call :probe "%~dp1python.exe"
  exit /b 0
)
"%~1" -B -c "import sys,playwright.sync_api,bs4,lxml.etree; from pathlib import Path; assert sys.version_info >= (3,10); p=Path(sys.argv[1]); s=sys.executable; p.is_file() and p.read_text(encoding='mbcs',errors='replace').strip()==s or p.write_text(s+'\n',encoding='mbcs')" "%~dp0.pyfound" >nul 2>nul
if not errorlevel 1 set /p XXT_FOUND=<"%~dp0.pyfound"
exit /b 0
