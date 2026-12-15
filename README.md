# Yellampalli Premier League Auction 2027

FastAPI + SQLite — village cricket auction (admin, captains, public live).

## Local run

**Windows:** `install.bat` then `start.bat` → http://127.0.0.1:8080  

**WSL:** `./install-wsl.sh` once, `./start-wsl.sh` → http://127.0.0.1:8090  

| Role | URL |
|------|-----|
| Organiser | `/admin/login` (PIN, default in `credentials.example.md`) |
| Live hall | `/live` |
| Captain | `/captain/login` (PINs 1001–1004) |

## Deploy online (Render)

Push to GitHub → [Render](https://render.com) **Web Service** → disk **`/app/data`**, env **`ADMIN_PIN`**, **`AUCTION_SECRET_KEY`**, **`AUCTION_DATA_DIR=/app/data`**.  
Details: **[deploy/README.md](deploy/README.md)**.

Never commit `.venv/`, `data/`, or `credentials.local.md`.

## Docs

- [docs/GO-LIVE-TEST.md](docs/GO-LIVE-TEST.md) — **full test checklist before event**
- [docs/AUCTION-RUNBOOK.md](docs/AUCTION-RUNBOOK.md) — event-day steps
- [docs/ypl-roster-2027.csv](docs/ypl-roster-2027.csv) — player list (name + mobile)