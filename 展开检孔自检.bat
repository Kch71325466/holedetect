@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
"%~dp0runtime\python.exe" -I -B -X utf8 -u "%~dp0tests\verify_fusion.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo [FAILED] Please review the output above.
if "%~1"=="" pause
exit /b %RC%
