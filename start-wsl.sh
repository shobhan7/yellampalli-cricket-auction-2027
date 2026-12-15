#!/usr/bin/env bash
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
  echo "Run once: ./install-wsl.sh"
  exit 1
fi

export AUCTION_DATA_DIR="${AUCTION_DATA_DIR:-$HOME/.yellampalli-auction-data}"
mkdir -p "$AUCTION_DATA_DIR/uploads"
PROJECT_DB="$(pwd)/data/auction.db"
if [[ ! -f "$AUCTION_DATA_DIR/auction.db" && -f "$PROJECT_DB" ]]; then
  echo "Copying database to fast path: $AUCTION_DATA_DIR"
  cp "$PROJECT_DB" "$AUCTION_DATA_DIR/" || true
  [[ -d "$(pwd)/data/uploads" ]] && cp -r "$(pwd)/data/uploads/"* "$AUCTION_DATA_DIR/uploads/" 2>/dev/null || true
fi

PORT="${PORT:-8090}"
RELOAD_ARG=""
if [[ "${RELOAD:-}" == "1" ]]; then
  RELOAD_ARG="--reload"
  echo "Dev reload on (slow on /mnt/c)."
fi

echo "Data: $AUCTION_DATA_DIR"
echo "Use this URL in Windows browser:"
echo "  http://127.0.0.1:${PORT}"
echo "Test in WSL: curl -s http://127.0.0.1:${PORT}/ping"
exec .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" $RELOAD_ARG