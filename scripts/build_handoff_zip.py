"""Write ypl_render_handoff.zip in project root for git + Render deploy."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import APP_BUILD_ID, BASE_DIR
from app.db import get_conn, get_settings, init_db
from app.handoff_zip import build_handoff_zip


def main() -> None:
    init_db()
    with get_conn() as conn:
        year = int(get_settings(conn)["event_year"] or 2027)
    data = build_handoff_zip(year)
    out = BASE_DIR / f"ypl_render_handoff_{year}.zip"
    out.write_bytes(data)
    print(f"Wrote {out} ({len(data):,} bytes) build {APP_BUILD_ID}")


if __name__ == "__main__":
    main()