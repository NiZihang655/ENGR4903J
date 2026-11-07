@echo off
setlocal
set PYTHONDONTWRITEBYTECODE=1
py -3.11 -B "%~dp0tools\launch.py"
if errorlevel 1 pause
endlocal
