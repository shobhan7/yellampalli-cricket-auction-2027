# Go-live test checklist

Use this once after deploy (Render) or locally (`start.bat` → http://127.0.0.1:8080).

## 1. Health

- Open `/health` → `{"ok":true}`

## 2. Organiser (admin)

1. `/admin/login` — PIN from Render env `ADMIN_PIN`
2. **Import roster:** Admin → Players → upload `docs/ypl-roster-2027.csv`
3. **Headline:** Event & live text → save headline (shows on `/` and `/live`)
4. **When auction ends:** same section → **Message when auction ends** (thank-you text on home + live)
4. **Top controls:** **⏸ PAUSE** and **▶ RESUME** are the **first** buttons (admin + live when logged in)
5. **START AUCTION NOW** → **START NEXT** → timer runs
6. **PAUSE** → timer freezes on live + captain pages → **RESUME**
7. Captain bids (step 3) → **SOLD → NEXT**

## 3. Captain (×4 teams)

1. `/captain/login` — PINs **1001–1004** (change in admin if needed)
2. Bid buttons update within ~1s; timer matches `/live`
3. Change **team name only** (no logo)

## 4. Player

1. `/player/login` — registered **mobile**; password only if organiser set one
2. Profile shows status (pool / live / sold / unsold)
3. Live snippet updates; **Full live hall** → `/live`

Players without mobile in CSV use `PENDING001` etc. — organiser must edit phone in admin before they can log in with a real number.

## 5. Public

1. `/` — **only page** with full registered **name** list (no mobiles); live board + ended message
2. `/live` — team standings + current lot; **no** full waiting/sold name lists until auction **ended** (then final squads)

## 6. Render production

- Disk mounted at `/app/data` (roster survives restarts)
- `ADMIN_PIN`, `AUCTION_SECRET_KEY`, `AUCTION_DATA_DIR=/app/data` set
- After git push: wait for deploy → **Ctrl+F5** (cache bust `?v=20271221` on CSS/JS)

## Share on event day

| Who | URL |
|-----|-----|
| Crowd / players | `/` and `/live` |
| Captains | `/captain/login` |
| Organiser | `/admin` or `/live` while logged in (controls at **top**) |