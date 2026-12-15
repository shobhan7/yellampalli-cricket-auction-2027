# Yellampalli auction — credentials (template)

Copy this file to **`credentials.local.md`** and fill in your real values.
`credentials.local.md` is gitignored and stays on your machine only.

## Organiser (admin)

| Field | Default (change for event) | Env variable |
|-------|----------------------------|--------------|
| Admin PIN | `2506` | `ADMIN_PIN` |
Login: http://localhost:8090/admin/login — **organiser PIN only** (env `ADMIN_PIN`).

## Captain team PINs

Set in **Admin desk → Teams**. Default on fresh database:

| Team | Captain PIN |
|------|-------------|
| Team A | `1001` |
| Team B | `1002` |
| Team C | `1003` |
| Team D | `1004` |

Login: http://localhost:8080/captain/login

## Players

| Rule | Detail |
|------|--------|
| Login | Mobile number + password |
| Default password | Same as mobile (unless admin changes it in desk) |

Login: http://localhost:8080/player/login

## Production / hosting

On Render (or similar), set env vars instead of this file:

- `ADMIN_PIN`
- `ADMIN_USER`
- `ADMIN_PASS`
- `AUCTION_SECRET_KEY` (long random string for session cookies)