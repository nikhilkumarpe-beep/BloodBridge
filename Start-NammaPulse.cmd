@echo off
setlocal
cd /d "%~dp0"
set "BRIDGE_MODE=local"
set "BRIDGE_DB="
set "BRIDGE_SECRET="
if not exist ".bridge-env\Scripts\python.exe" (
  py -3 -m venv .bridge-env || python -m venv .bridge-env || goto failed
)
".bridge-env\Scripts\python.exe" -c "import flask,waitress" 2>nul || ".bridge-env\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
".bridge-env\Scripts\python.exe" launch_local.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Check that Python 3.11 or newer is installed, internet is available for setup, and port 5000 is free.
pause
exit /b 1
