"""Normalize exact handles shared by the browser, workbook and state store."""

import re
from urllib.parse import urlsplit

_HANDLE = re.compile(r"[A-Za-z0-9._]{1,30}")
_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}
_NON_PROFILE_ROUTES = {
    "accounts", "direct", "explore", "p", "reel", "reels", "stories", "tv",
}


def normalize_username(value: object) -> str:
    """Accept a handle or a single-segment Instagram profile URL."""
    raw = str(value or "").strip()
    cleaned = raw.split("?", 1)[0].split("#", 1)[0].strip("/")
    if "://" in raw or "/" in cleaned or cleaned.lower() in _HOSTS:
        try:
            parsed = urlsplit(raw if "://" in raw else f"https://{raw.lstrip('/')}")
            path = parsed.path.strip("/")
            if (
                parsed.scheme not in {"http", "https"}
                or parsed.netloc.lower() not in _HOSTS
                or path.lower() in _NON_PROFILE_ROUTES
            ):
                return ""
            cleaned = path
        except ValueError:
            return ""
    else:
        cleaned = cleaned.lstrip("@").strip()
    return cleaned.lower() if _HANDLE.fullmatch(cleaned) else ""
