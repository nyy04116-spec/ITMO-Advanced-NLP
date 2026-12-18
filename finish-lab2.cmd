@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\..\work\venv\Scripts\python.exe"
set PYTHONUTF8=1
set LAB2_PROGRESS=1
set LANGSMITH_TRACING=false
set LANGCHAIN_TRACING_V2=false
if not defined QWEN_BASE_URL if exist "..\..\work\school-endpoint.txt" set /p QWEN_BASE_URL=<"..\..\work\school-endpoint.txt"
echo Lab 2 - finish existing reports. Connect to the university VPN first.
echo Enter the course token once. Input is hidden.
"%PY%" -u -m harness.conclude %*
echo Report stage ended. You can disconnect the VPN now.
pause
