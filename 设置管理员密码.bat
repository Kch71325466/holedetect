@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
"%~dp0runtime\python.exe" -I -B -X utf8 "%~dp0app\admin_access.py"
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%
