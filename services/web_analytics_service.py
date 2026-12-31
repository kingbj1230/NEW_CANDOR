"""Default-off, preview-only configuration for anonymous page-level analytics."""

import re

# Exact matching intentionally excludes all detail IDs, searches, private pages
# and account/auth paths, even if a detail page is otherwise public.
PUBLIC_ANALYTICS_PATHS = frozenset({
    "/", "/politicians", "/promises", "/elections", "/progress",
    "/scorecard", "/compare", "/methodology", "/hall-of-fame",
})
_SCRIPT_PATTERN = re.compile(r"/(?:[A-Za-z0-9_-]+|_vercel/insights)/script\.js\Z")


def analytics_script_path(environ, *, page_path, query_string, signed_in, nonce):
    # Preview validation must precede any separate approved production rollout.
    if environ.get("CANDORA_WEB_ANALYTICS") != "1" or environ.get("VERCEL_ENV") != "preview":
        return ""
    if page_path not in PUBLIC_ANALYTICS_PATHS or query_string or signed_in or not nonce:
        return ""
    path = environ.get("CANDORA_WEB_ANALYTICS_SCRIPT_PATH", "")
    return path if isinstance(path, str) and _SCRIPT_PATTERN.fullmatch(path) else ""
