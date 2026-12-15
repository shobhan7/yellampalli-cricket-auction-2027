# Deploy online (Render)

## What to push to Git

Include: `app/`, `requirements.txt`, `render.yaml`, `Dockerfile`, `docs/sample-players-import.xlsx`

**Do not commit:** `.venv/`, `data/`, `credentials.local.md`, `*.db`

## Render web service

1. Push this repo to **GitHub** (or Gerrit mirror).
2. [Render.com](https://render.com) → **New Web Service** → connect repo (or **Blueprint** from `render.yaml`).
3. **Build:** `pip install -r requirements.txt`
4. **Start:** `python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT`
5. **Disk:** mount `/app/data` (1 GB) for SQLite.
6. **Env:** `AUCTION_DATA_DIR=/app/data`, `ADMIN_PIN`, `AUCTION_SECRET_KEY` (long random string).
7. Test: `https://YOUR-SERVICE.onrender.com/health` → `{"ok":true}`.

Share `/live`, `/admin/login`, `/captain/login` on that host.

Pushes to the connected branch redeploy automatically when **Auto-Deploy** is on.

## Windows (local only)

`install.bat` → `start.bat` → http://127.0.0.1:8080

## WSL (local only)

`./install-wsl.sh` once → `./start-wsl.sh` → http://127.0.0.1:8090