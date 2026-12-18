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
echo Lab 2 - keep your university VPN connected. Enter the token once, input is hidden.
echo Three experiments will run. A baseline context stop and a four-step pause are expected.
"%PY%" -u -m harness.demo
echo Run ended. Disconnect the VPN and review the saved files under .lab2.
pause
