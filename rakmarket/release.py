"""Public deployment identifier. No environment values or secrets."""
from urllib.parse import urlencode

RELEASE = "2026.11.30-r9"


def mini_app_url(base, page="market"):
    return base + "?" + urlencode({"page": page, "v": RELEASE})
