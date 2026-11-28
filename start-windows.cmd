@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "APP_PY=.venv-win\Scripts\python.exe"

if exist "%APP_PY%" goto dependencies
py -3 -c "import sys; raise SystemExit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv .venv-win
    if errorlevel 1 goto fail
    goto dependencies
)
python -c "import sys; raise SystemExit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 (
    echo Install Python 3.11 or newer from https://www.python.org/downloads/windows/ and run this file again.
    goto fail
)
python -m venv .venv-win
if errorlevel 1 goto fail

:dependencies
"%APP_PY%" -c "import serial; raise SystemExit(serial.VERSION != '3.5')" >nul 2>&1
if errorlevel 1 (
    "%APP_PY%" -m pip install -r requirements.txt
    if errorlevel 1 goto fail
)
"%APP_PY%" -m pc.charm_web --open-browser %*
if errorlevel 1 goto fail
popd
exit /b 0

:fail
echo.
echo MHGU Workbench could not start. See the error above.
pause
popd
exit /b 1
