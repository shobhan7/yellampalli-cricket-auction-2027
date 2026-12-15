# Push this folder to GitHub (for Shobhan)

Target repo (empty or replace all):  
**https://github.com/shobhan7/yellampalli-cricket-auction-2027**

## What is included
- Full FastAPI auction app (`app/`, `requirements.txt`, `Dockerfile`, `render.yaml`)
- **Not** included: `.venv`, `data/`, `*.db`, `credentials.local.md` (secrets stay local)

## Push steps (Git Bash or terminal)

```bash
cd yellampalli-cricket-auction-2027-FOR-GIT
git init -b main
git add -A
git status
# confirm no .venv or data/ listed
git commit --trailer "Co-authored-by: Grok Build <cursoragent@cursor.com>" -m "Yellampalli auction app for deploy"
git remote add origin https://github.com/shobhan7/yellampalli-cricket-auction-2027.git
git push -u origin main
```

If GitHub repo already has commits (e.g. README only):

```bash
git pull origin main --allow-unrelated-histories
# resolve if needed, then:
git push -u origin main
```

Or force replace (only if Shobhan agrees):

```bash
git push -u origin main --force
```

## After push — Render.com
1. New **Web Service** → connect this GitHub repo.
2. **Build:** `pip install -r requirements.txt`
3. **Start:** `python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. **Env vars:** `ADMIN_PIN` (organiser PIN), `AUCTION_SECRET_KEY` (long random), `AUCTION_DATA_DIR`=`/app/data`
5. **Disk:** mount `/app/data`, 1 GB.
6. Test: `https://YOUR-SERVICE.onrender.com/health` → `{"ok":true}`

## Optional Netlify
Edit `netlify.toml`: replace `REPLACE-ME` with Render hostname, then deploy Netlify from same repo.

## Local test before push
Windows: `install.bat` then `start.bat` → http://127.0.0.1:8080/live
