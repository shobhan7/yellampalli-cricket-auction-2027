# Push to GitHub for Render

1. Unzip this folder.
2. Open terminal in the project root (folder with `app/` and `requirements.txt`).
3. If no git yet:
   ```bash
   git init
   git remote add origin https://github.com/shobhan7/yellampalli-cricket-auction-2027.git
   ```
4. Commit and push:
   ```bash
   git add .
   git commit -m "YPL auction — live desk + separate player desk"
   git push -u origin main
   ```
5. Render will auto-deploy if connected to `main`.

**Do not commit:** `.venv/`, `data/`, `*.db`, passwords in `credentials.local.md`

**Render (512 MB):** read `docs/RENDER-512.md`. Use `requirements-render.txt` in build.  
**Env:** `AUCTION_DATA_DIR=/app/data`, `AUCTION_SECRET_KEY`, `ADMIN_PIN`, `LOW_MEMORY=true`, persistent disk at `/app/data`.