"""Replace all auction players with docs/ypl-roster-2027.csv roster.
Run from project root: python scripts/reload_ypl_roster.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import importlib.util

from app.db import get_conn, init_db


def _seed() -> None:
    path = ROOT / "scripts" / "seed_ypl_players.py"
    spec = importlib.util.spec_from_file_location("seed_ypl_players", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(mod)
    mod.main()


def main() -> None:
    init_db()
    with get_conn() as conn:
        conn.execute("DELETE FROM bids")
        conn.execute("UPDATE auction_state SET current_player_id = NULL, current_bid = 0, high_team_id = NULL, lot_ends_at = NULL, paused = 0")
        conn.execute("DELETE FROM players")
        conn.execute("UPDATE event_settings SET auction_status = 'setup' WHERE id = 1")
    _seed()
    print("All players cleared and YPL roster loaded.")


if __name__ == "__main__":
    main()