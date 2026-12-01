@echo off
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
if not exist ".env" copy /Y ".env.example" ".env" >nul
where python >nul 2>nul
if %errorlevel%==0 (
  python start.py
) else (
  py -3 start.py
)
if errorlevel 1 pause
endlocal
