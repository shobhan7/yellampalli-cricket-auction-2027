@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "PYLAUNCH=python"
where py >nul 2>&1 && set "PYLAUNCH=py -3"

echo === Yellampalli auction - local setup ===
%PYLAUNCH% --version
if errorlevel 1 (
  echo Install Python 3.10+ from https://www.python.org/downloads/
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment .venv ...
  %PYLAUNCH% -m venv .venv
  if errorlevel 1 exit /b 1
)

set "PY=.venv\Scripts\python.exe"
set "PIP_TRUST=--trusted-host pypi.org --trusted-host pypi.python.org --trusted-host files.pythonhosted.org"

"%PY%" -m pip install -U pip %PIP_TRUST%
"%PY%" -m pip install -r requirements.txt %PIP_TRUST%
"%PY%" -c "import uvicorn; print('OK: uvicorn', uvicorn.__version__)"
if errorlevel 1 (
  echo.
  echo Install failed. If you are on a corporate network, connect VPN or use WSL in Linux home:
  echo   cp -r . ~/yellampalli-auction ^&^& cd ~/yellampalli-auction ^&^& ./install-wsl.sh
  exit /b 1
)
echo.
echo Done. Double-click start.bat
exit /b 0