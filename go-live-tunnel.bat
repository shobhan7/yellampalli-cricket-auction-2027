@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo.
echo === Yellampalli auction - public link (no GitHub) ===
echo.

where cloudflared >nul 2>&1
if errorlevel 1 (
  echo cloudflared is not installed or not on PATH.
  echo Install: winget install Cloudflare.cloudflared
  echo Or download: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
  echo Close this window after install, then run this file again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  call "%~dp0install.bat"
  if errorlevel 1 exit /b 1
)

echo Starting auction server in a new window ...
start "YPL Auction Server" cmd /k "cd /d ""%~dp0"" && .venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8080"

echo Waiting 8 seconds for server startup ...
timeout /t 8 /nobreak >nul

echo.
echo Your PUBLIC link will appear below (https://....trycloudflare.com)
echo Share:  YOUR-LINK/live
echo Admin:  YOUR-LINK/admin/login
echo Captain: YOUR-LINK/captain/login
echo.
echo Keep BOTH windows open during the auction. Ctrl+C here stops the public link.
echo.

cloudflared tunnel --url http://127.0.0.1:8080