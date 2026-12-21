import re


# Role label returned instead of an evaluator email address in public API
# responses. The detail UI already renders email-like values as "평가자".
EVALUATOR_MASK_LABEL = "평가자"
INTERNAL_IDENTIFIER_KEYS = frozenset({"created_by", "updated_by"})
EVALUATOR_KEYS = frozenset({"evaluator", "progress_evaluator"})
_EMAIL_LIKE_RE = re.compile(r"^[^@\s]+@[^@\s]+$")


def is_email_like(value):
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not text or "@" not in text:
        return False
    return bool(_EMAIL_LIKE_RE.match(text))


def mask_evaluator_value(value):
    """Replace email-like evaluator values with a role label; keep others."""
    if is_email_like(value):
        return EVALUATOR_MASK_LABEL
    return value


def sanitize_public_payload(value):
    """Return a copy safe for public API responses.

    - Removes internal user identifiers (created_by, updated_by) at any depth.
    - Masks email-like evaluator / progress_evaluator values at any depth.
    """
    if isinstance(value, list):
        return [sanitize_public_payload(item) for item in value]
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if key in INTERNAL_IDENTIFIER_KEYS:
                continue
            if key in EVALUATOR_KEYS:
                cleaned[key] = mask_evaluator_value(item)
                continue
            cleaned[key] = sanitize_public_payload(item)
        return cleaned
    return value
