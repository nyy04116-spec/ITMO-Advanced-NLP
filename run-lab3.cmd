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
set LAB2_PROGRESS=1
if not defined QWEN_BASE_URL if exist "..\..\work\school-endpoint.txt" set /p QWEN_BASE_URL=<"..\..\work\school-endpoint.txt"
echo Lab 3 - keep your university VPN connected. Enter the token once, input is hidden.
echo Two planned pauses are automatic. Keep this window open until the final message.
"%PY%" -u -m navigation.demo
if errorlevel 1 (
 echo PAUSED OR FAILED. Disconnect VPN and let Codex inspect the local files.
) else (
 echo SUCCESS. Disconnect VPN and tell Codex that Lab 3 finished.
)
pause
