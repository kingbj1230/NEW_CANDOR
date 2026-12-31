"""Read-only helper for matching actual office term dates to election links."""
from datetime import date


def term_end_for_pair(terms, candidate_id, election_id):
    matches = [
        row for row in (terms or [])
        if candidate_id is not None and election_id is not None
        and str(row.get("candidate_id")) == str(candidate_id)
        and str(row.get("election_id")) == str(election_id)
    ]
    if not matches:
        return None
    latest = max(matches, key=lambda row: (str(row.get("term_start") or ""), str(row.get("id") or "")))
    value = str(latest.get("term_end") or "")
    try:
        return date.fromisoformat(value).isoformat() if len(value) == 10 else None
    except ValueError:
        return None
