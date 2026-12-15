# Auction site not working

## 1. Render deploy fails or restarts

- Set env **`ADMIN_PIN`** (e.g. `2506`).
- Disk mounted at **`/app/data`** — set **`AUCTION_DATA_DIR=/app/data`**.
- Build: `pip install -r requirements.txt`
- Start: `python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Check **`/health`** → `{"ok":true}`

Free tier may sleep ~15 min; first page load can take 30–60 seconds.

## 2. Local (Windows) not working

```text
install.bat
start.bat
```

Open http://127.0.0.1:8080/live

## 3. Admin login fails

- Use organiser PIN from `credentials.example.md` or env `ADMIN_PIN` on Render.
- Open **logout** first: `/logout` then `/admin/login` again.
- Do not mix `localhost` and `127.0.0.1` in the same browser session.

## 4. Excel import

Sample: `docs/sample-players-import.xlsx` — columns **name**, **phone**, **group**.  
Admin desk → **Import players (Excel / CSV)**.