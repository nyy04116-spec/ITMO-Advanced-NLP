@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\..\work\venv\Scripts\python.exe"
set PYTHONUTF8=1
if not exist workspace "%PY%" -m lab.seed
echo Start local Elasticsearch and connect to the ITMO VPN before indexing.
"%PY%" -m lab.cli
if errorlevel 1 pause
