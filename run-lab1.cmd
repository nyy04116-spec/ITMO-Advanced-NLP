@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\..\work\venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Python environment missing. See README.md.
  pause
  exit /b 1
)
set PYTHONUTF8=1
set LANGSMITH_TRACING=false
set LANGCHAIN_TRACING_V2=false
echo Lab 1 - ITMO Qwen and local Elasticsearch
echo Connect the ITMO VPN, then paste the course token and press Enter.
echo Input is invisible. Only the teaching fixtures will be used.
"%PY%" -u -m lab.demo
echo You can disconnect the VPN now. Review the saved results.
pause
