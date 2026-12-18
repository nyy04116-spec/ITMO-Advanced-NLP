@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\..\work\venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Install requirements.txt first.
  pause
  exit /b 1
)
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
if not defined QWEN_BASE_URL if exist "..\..\work\school-endpoint.txt" set /p QWEN_BASE_URL=<"..\..\work\school-endpoint.txt"
echo Lab 4 - Temporal and course Qwen
echo Stay connected to the university VPN. Enter the token once at the hidden prompt.
echo Two Worker restarts, a partial report and a publication retry are deliberate.
echo Wait for both scheduled reports. Keep this window open.
"%PY%" -u -m automation.demo
if errorlevel 1 (
  echo STOPPED. Disconnect VPN and ask Codex to inspect the latest Lab 4 run.
) else (
  echo SUCCESS. Disconnect VPN and tell Codex that Lab 4 finished.
)
pause
