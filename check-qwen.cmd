@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\..\work\venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Install the project environment first. See README.md.
  pause
  exit /b 1
)
set PYTHONUTF8=1
echo Connect to the university VPN first. Paste your token at the hidden prompt, then press Enter.
echo The input stays invisible. The check can take several minutes.
echo Do not paste your token in chat.
"%PY%" -m lab.qwen
if not errorlevel 1 echo Saved runs\qwen-check.json. You can disconnect the VPN now.
pause
