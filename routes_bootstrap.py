import sys

_core = None


def _core_module():
    """Return the module that owns the single served Flask instance.

    app.py registers itself as sys.modules["app"] before importing route
    modules, even when the host loads it under another module name, so the
    lookup below always resolves to the module actually being served. The
    import is deferred until first use so importing routes_bootstrap never
    triggers a re-entrant import of app.py (and the circular imports that
    used to cause).
    """
    global _core
    module = sys.modules.get("app")
    if module is not None and getattr(module, "app", None) is not None:
        _core = module
        return module
    if _core is None:
        import app as _imported_app

        _core = _imported_app
    return _core


def bind_core(namespace):
    """Copy app.py globals into a route module namespace."""
    core = _core_module()
    for name, value in core.__dict__.items():
        if not name.startswith("__"):
            namespace.setdefault(name, value)


def build_pledge_patch_payload(validated, now_iso):
    """Create a consistent pledge PATCH payload from validated pledge fields."""
    return {
        "candidate_election_id": validated["candidate_election_id"],
        "sort_order": validated["sort_order"],
        "title": validated["title"],
        "raw_text": validated["raw_text"],
        "category": validated["category"],
        "parse_type": validated["parse_type"],
        "structure_version": validated["structure_version"],
        "fulfillment_rate": validated["fulfillment_rate"],
        "status": validated["status"],
        "updated_at": now_iso,
        "updated_by": None,
    }


def runtime_error_response(
    exc,
    *,
    default_message,
    network_message=None,
    foreign_key_message=None,
    schema_message=None,
    debug_prefix=None,
):
    """Map runtime errors to HTTP status/message consistently."""
    core = _core_module()
    status = 500
    message = default_message

    if foreign_key_message and core._is_foreign_key_runtime_error(exc):
        status = 409
        message = foreign_key_message
    elif network_message and core._is_network_runtime_error(exc):
        status = 503
        message = network_message
    elif schema_message and core._is_missing_schema_runtime_error(exc):
        status = 500
        message = schema_message
    elif debug_prefix and not core.IS_PRODUCTION:
        message = f"{debug_prefix}: {exc}"

    return core.jsonify({"error": message}), status
