"""Public visibility guard for election types.

Until the National Assembly (국회의원) data is ready to be shown, public
screens, public APIs and sitemap.xml expose only 대통령 elections. Admin
sessions (is_admin=True) always see every election type, and every pledge
status, exactly as before.

One-switch release
------------------
Set the environment variable below and redeploy (Vercel) or restart the
server to open more election types to the public:

    PUBLIC_ALLOWED_ELECTION_TYPES=대통령,국회의원

or edit DEFAULT_PUBLIC_ALLOWED_ELECTION_TYPES in this file. No other code
change is needed. A blank / unset value falls back to the default (대통령).
The value is read on every request and is also part of the public cache key,
so flipping it never serves a stale cache from the previous setting.

Rules
-----
- Election rows whose election_type is blank/NULL are treated as 대통령, the
  same fallback the title formatter uses (elections.election_type defaults
  to 대통령 on create).
- A candidate_election link / pledge / progress row is public only when its
  election type is allowed.
- A candidate with election links is public when at least one link is
  allowed (so a mixed politician such as 이재명 shows only the 대통령
  history and pledges). A legacy candidate with no election links at all
  stays visible as before; there is no election data to hide for it.
"""

import os

from utils.app_value_utils import _PRESIDENTIAL_ELECTION_TYPE_ALIASES

DEFAULT_ELECTION_TYPE = "대통령"
DEFAULT_PUBLIC_ALLOWED_ELECTION_TYPES = ("대통령",)
PUBLIC_ALLOWED_ELECTION_TYPES_ENV = "PUBLIC_ALLOWED_ELECTION_TYPES"

_ALIAS_TO_CANONICAL = {
    " ".join(str(alias or "").split()).lower(): DEFAULT_ELECTION_TYPE
    for alias in _PRESIDENTIAL_ELECTION_TYPE_ALIASES
}


def normalize_election_type(value):
    """Canonical election_type for comparisons (blank -> 대통령, aliases -> 대통령)."""
    text = " ".join(str(value if value is not None else "").split()).strip()
    if not text:
        return DEFAULT_ELECTION_TYPE
    return _ALIAS_TO_CANONICAL.get(text.lower(), text)


_DEFAULT_ALLOWED_SET = frozenset(
    normalize_election_type(value) for value in DEFAULT_PUBLIC_ALLOWED_ELECTION_TYPES
)


def public_allowed_election_types():
    """Election types visible to non-admin visitors (normalized frozenset)."""
    raw = os.getenv(PUBLIC_ALLOWED_ELECTION_TYPES_ENV)
    if raw is None or not str(raw).strip():
        return _DEFAULT_ALLOWED_SET
    allowed = {
        normalize_election_type(part)
        for part in str(raw).replace(";", ",").split(",")
        if str(part).strip()
    }
    return frozenset(allowed) or _DEFAULT_ALLOWED_SET


def public_allowed_for_request(is_admin):
    """Allowed election types for this request; None means unrestricted (admin)."""
    if is_admin:
        return None
    return public_allowed_election_types()


def visibility_cache_variant(is_admin=False):
    """Cache-key fragment: 'admin', or 'public' (default switch) / 'public:...'."""
    if is_admin:
        return "admin"
    allowed = public_allowed_election_types()
    if allowed == _DEFAULT_ALLOWED_SET:
        return "public"
    return "public:" + ",".join(sorted(allowed))


def is_election_type_public(election_type):
    return normalize_election_type(election_type) in public_allowed_election_types()


def is_election_type_allowed(election_type, allowed_election_types):
    """True when election_type is allowed; None allowed set means unrestricted."""
    if allowed_election_types is None:
        return True
    return normalize_election_type(election_type) in allowed_election_types


def is_election_type_visible(election_type, is_admin=False):
    if is_admin:
        return True
    return is_election_type_public(election_type)


def election_type_from_election_value(value):
    """election_type from an embedded `election` value (dict or single-item list)."""
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        return value.get("election_type")
    return None


def election_type_from_map(election_map, election_id):
    if election_id is None:
        return None
    row = (election_map or {}).get(str(election_id))
    if isinstance(row, dict):
        return row.get("election_type")
    return None


def filter_links_by_election_type(links, election_map, allowed_election_types):
    """Keep candidate_election links whose election type is allowed."""
    rows = [row for row in (links or []) if isinstance(row, dict)]
    if allowed_election_types is None:
        return rows
    return [
        row
        for row in rows
        if is_election_type_allowed(
            election_type_from_map(election_map, row.get("election_id")),
            allowed_election_types,
        )
    ]


def is_candidate_publicly_visible(visible_links, all_links):
    """A candidate with links is public only when one of them is visible.

    Legacy candidates without any election link stay visible (unchanged).
    """
    if not all_links:
        return True
    return bool(visible_links)


def filter_candidates_by_visible_links(candidates, all_links, visible_links):
    """Drop candidates whose every election link belongs to a hidden type."""
    rows = [row for row in (candidates or []) if isinstance(row, dict)]
    linked_ids = {
        str(row.get("candidate_id"))
        for row in (all_links or [])
        if isinstance(row, dict) and row.get("candidate_id") is not None
    }
    if not linked_ids:
        return rows
    visible_ids = {
        str(row.get("candidate_id"))
        for row in (visible_links or [])
        if isinstance(row, dict) and row.get("candidate_id") is not None
    }
    return [
        row
        for row in rows
        if str(row.get("id")) not in linked_ids or str(row.get("id")) in visible_ids
    ]
