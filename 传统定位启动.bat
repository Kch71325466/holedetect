@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
title Steel Inspection - Classic locator
set "PIPE_BODY_LOCATOR=classic"
if not exist "%~dp0runtime\python.exe" (
  echo [ERROR] Extract the entire ZIP to a local folder first.
  pause
  exit /b 1
)
"%~dp0runtime\python.exe" -I -B -X utf8 -u "%~dp0deploy.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%
