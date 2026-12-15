# How to run the auction (step by step)

Base URL (WSL): **http://127.0.0.1:8090**

## Before event day

1. **Admin login** → `/admin/login` — **PIN only** (see `credentials.local.md`, default **2506**)

2. **Teams & captain PINs** (Admin desk → Teams)  
   - Default: Team A–D, captain PINs **1001**–**1004**  
   - Give each captain their PIN (and URL `/captain/login`).

3. **Import players** (see sample file below).

4. **Icon players** (optional): one retained player per team — set in admin, not auctioned.

5. **Groups / batches** (optional): assign players to Group 1–3; pick **active batch** in settings so only that pool is called.

6. **Settings**: purse ₹20L, base ₹20k, squad min/max, schedule time if you want a countdown on home/live.

---

## Sample import file

| File | Use |
|------|-----|
| `docs/sample-players-import.xlsx` | Excel import |
| `docs/sample-players-import.csv` | Same data, CSV |

**Columns (row 1 header):**

| name | phone | group |
|------|-------|-------|
| Optional | **Required** — 10-digit mobile | **Group name** — e.g. `Group 1`, `Group 2` (created if new) |

- Password for player login = **mobile number** (unless you change it in admin).
- Duplicate phones are skipped on import.

**Import in admin:**  
Admin desk → **Import Excel/CSV** → choose file → optional batch → Upload.

Regenerate `.xlsx` after editing the CSV:

```bash
.venv/bin/python scripts/make_sample_excel.py
```

---

## Live auction flow (simple)

| Step | Who | Action |
|------|-----|--------|
| 1 | Admin | Import players (see **Import** section on desk) |
| 2 | Admin | **START NEXT PLAYER** (big orange) — name goes to **/live** |
| 3 | Captains | **/captain** → bid buttons |
| 4 | Admin | **SOLD → NEXT** when bidding ends (or **PAUSE TIMER** if needed) |
| 5 | Admin | Use **Players by group** to see waiting / sold lists |
| 6 | Admin | **END AUCTION** when done |

**Rules (short):**  
30 seconds per lot; timer resets on each bid; max bid respects squad minimum + purse; squads 10–16 players.

---

## Roles during event

| Role | URL |
|------|-----|
| Public / family | `/live` |
| Captains | `/captain/login` → PIN |
| Admin | `/admin` |
| Players (check status) | `/player/login` — mobile + password |

---

## Quick dry run (no Excel)

```bash
.venv/bin/python scripts/seed_mock.py
```

Then admin → **Start** → call a player to block → captain **1001** bids → admin **Sold / next**.

---

## End of night

- Admin → export CSV if needed  
- Backup: copy `~/\.yellampalli-auction-data/auction.db` (WSL fast DB path)