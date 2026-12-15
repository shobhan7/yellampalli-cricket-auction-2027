#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if ! python3 -c "import venv" 2>/dev/null; then
  echo "Install venv support first:"
  echo "  sudo apt update && sudo apt install -y python3-venv python3-pip"
  exit 1
fi

if [[ -d .venv ]] && [[ ! -x .venv/bin/python ]]; then
  echo "Removing broken .venv ..."
  rm -rf .venv
fi

if [[ ! -d .venv ]]; then
  echo "Creating .venv — may be slow on /mnt/c ..."
  python3 -m venv .venv
fi

PY=".venv/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "venv failed. Copy to Linux home then install:"
  echo "  cp -r . ~/yellampalli-auction && cd ~/yellampalli-auction && ./install-wsl.sh"
  exit 1
fi

"$PY" -m ensurepip --upgrade 2>/dev/null || true
PIP_TRUST="--trusted-host pypi.org --trusted-host files.pythonhosted.org"
"$PY" -m pip install -U pip $PIP_TRUST
"$PY" -m pip install -r requirements.txt $PIP_TRUST
"$PY" -c "import uvicorn; print('OK: uvicorn', uvicorn.__version__)"
echo "Done. Run: ./start-wsl.sh"