@echo off
setlocal
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
set "EXITCODE=%ERRORLEVEL%"
if not "%~1"=="" exit /b %EXITCODE%
echo.
pause
exit /b %EXITCODE%
