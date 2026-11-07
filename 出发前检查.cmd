@echo off
setlocal
set PYTHONDONTWRITEBYTECODE=1
py -3.11 -B "%~dp0tools\preflight.py" verify
if errorlevel 1 goto done
start "" "%~dp0README.md"
:done
pause
endlocal
