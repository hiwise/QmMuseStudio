@echo off
setlocal
for %%I in ("%~dp0.") do set "CANVAS_DIR=%%~fI"
set "LOG_DIR=%CANVAS_DIR%\logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

where.exe npx.cmd >nul 2>&1
if errorlevel 1 (
    echo [canvas] npx.cmd not found. Install Node.js 22+ and add it to PATH.
    exit /b 1
)

if not defined MUSE_CANVAS_PORT set "MUSE_CANVAS_PORT=17371"

echo [canvas] data-dir = %CANVAS_DIR%
echo [canvas] port     = %MUSE_CANVAS_PORT%
call npx.cmd -y @basketikun/infinite-canvas@latest serve --data-dir "%CANVAS_DIR%" --port %MUSE_CANVAS_PORT% >> "%LOG_DIR%\canvas.out.log" 2>&1
exit /b %ERRORLEVEL%
