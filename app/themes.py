"""Site-wide colour themes (admin picks one for everyone)."""

SITE_THEMES = [
    ("ocean", "Ocean blue"),
    ("midnight", "Midnight"),
    ("sunset", "Sunset"),
    ("violet", "Royal violet"),
    ("mint", "Fresh mint"),
    ("gold", "Gold night"),
]

VALID_THEMES = {t[0] for t in SITE_THEMES}
DEFAULT_THEME = "ocean"


def normalize_theme(raw: str) -> str:
    key = (raw or "").strip().lower()
    return key if key in VALID_THEMES else DEFAULT_THEME