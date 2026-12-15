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

echo.
echo Open: http://localhost:8080
echo Stop server: Ctrl+C
"%PY%" -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8080