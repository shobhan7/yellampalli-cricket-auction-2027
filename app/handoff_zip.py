"""ZIP bundle for a friend to git-push (code + season snapshot, no venv/db secrets)."""

import io
import zipfile
from pathlib import Path
from typing import Iterable, Tuple

from app.config import APP_BUILD_ID, BASE_DIR, DATA_DIR


def _project_files() -> Iterable[Tuple[Path, str]]:
    """(disk path, archive path) for handoff."""
    root = BASE_DIR
    include_dirs = ("app", "docs", "deploy", "scripts")
    include_files = (
        "requirements.txt",
        "requirements-render.txt",
        "render.yaml",
        "Dockerfile",
        "start.bat",
        "start-fresh.bat",
        "install.bat",
        "README.md",
        ".gitignore",
    )
    skip_parts = {".venv", "__pycache__", ".git", "data", "uploads", ".pytest_cache"}
    for name in include_files:
        p = root / name
        if p.is_file():
            yield p, name
    for dname in include_dirs:
        base = root / dname
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(root)
            if any(part in skip_parts for part in rel.parts):
                continue
            if path.suffix in (".pyc", ".db", ".db-wal", ".db-shm"):
                continue
            yield path, str(rel).replace("\\", "/")


def build_handoff_zip(year: int) -> bytes:
    buf = io.BytesIO()
    season = DATA_DIR / f"season_{year}.json"
    readme = (
        f"YPL handoff — build {APP_BUILD_ID}\n\n"
        "1. Unzip into a folder.\n"
        "2. See docs/PUSH-FOR-FRIEND.md for git push.\n"
        "3. Render 512 MB: docs/RENDER-512.md + requirements-render.txt.\n"
        f"4. Optional season JSON: data/season_{year}.json\n"
        "Do not commit .venv/ or auction.db.\n"
    )
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("HANDOFF-README.txt", readme)
        for disk, arc in _project_files():
            zf.write(disk, arcname=arc)
        if season.is_file():
            zf.write(season, arcname=f"data/season_{year}.json")
    return buf.getvalue()