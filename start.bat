@echo off
setlocal EnableExtensions
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo First run - installing dependencies ...
  call "%~dp0install.bat"
  if errorlevel 1 exit /b 1
)

set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import uvicorn" 2>nul
if errorlevel 1 (
  call "%~dp0install.bat"
  if errorlevel 1 exit /b 1
)

set "PORT=17877"
echo.
echo Open: http://127.0.0.1:%PORT%  (footer: Build 20261216-season-freeze-v7)
echo If you see an old UI, run start-fresh.bat instead.
echo Stop server: Ctrl+C
set "AUCTION_PORT=%PORT%"
"%PY%" -m uvicorn app.main:app --reload --host 127.0.0.1 --port %PORT%