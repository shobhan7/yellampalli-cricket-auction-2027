@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "PORT=17877"

echo Stopping old servers on ports 8080, 8765, 8777, and %PORT% ...
for %%P in (8080 8765 8777 %PORT%) do (
  for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%P" ^| findstr LISTENING') do (
    taskkill /PID %%a /F >nul 2>&1
  )
)

if not exist ".venv\Scripts\python.exe" call "%~dp0install.bat"

echo.
echo ============================================
echo   USE ONLY THIS ADDRESS:
echo   http://127.0.0.1:%PORT%
echo.
echo   Check footer: Build 20261216-season-freeze-v7
echo   Admin:        http://127.0.0.1:%PORT%/admin
echo   Themes:       http://127.0.0.1:%PORT%/admin/event#site-theme
echo ============================================
echo Stop: Ctrl+C
echo.

set "AUCTION_PORT=%PORT%"
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT% --reload