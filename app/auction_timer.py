"""Single source for lot countdown — same value for live, admin, and captain polls."""

from datetime import datetime, timezone


from typing import Optional


def timer_seconds(state: Optional[dict]) -> int:
    if not state:
        return 0
    if int(state.get("paused") or 0):
        ms = state.get("paused_remaining_ms")
        if ms is not None:
            return max(0, int((int(ms) + 999) / 1000))
        return 0
    ends = state.get("lot_ends_at")
    if not ends:
        return 0
    try:
        end = datetime.fromisoformat(ends)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        return max(0, int((end - now).total_seconds() + 0.999))
    except (TypeError, ValueError):
        return 0