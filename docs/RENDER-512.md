# Render — 512 MB plan

This app is tuned for **one worker** and a **small dependency set** on Render.

## Service settings

- **Build:** `pip install -r requirements-render.txt`
- **Start:** `python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
- **Health:** `/health`
- **Disk:** mount `/app/data` (1 GB is enough for SQLite + uploads)

## Env (required)

| Key | Value |
|-----|--------|
| `AUCTION_DATA_DIR` | `/app/data` |
| `AUCTION_SECRET_KEY` | long random string |
| `ADMIN_PIN` | your auction PIN (or set later via master login) |
| `LOW_MEMORY` | `true` |

Optional: `ADMIN_PIN_RESET_CODE`, `ADMIN_RESET_USER`, `RENDER=true` (auto LOW_MEMORY if set).

## Memory tips

- Use **Excel** exports on Render; **Players PNG** is disabled when `LOW_MEMORY=true` (saves RAM).
- Do not run multiple workers on 512 MB.
- After deploy, set site theme once in Admin → Event (header colours follow the theme).

## Organiser master login

- **Player login:** mobile `admin` + master password → set new auction PIN.
- **Admin login:** enter master password in PIN box → set new auction PIN.

Default master password is in env `ADMIN_PIN_RESET_CODE` (factory default documented in `credentials.example.md`).