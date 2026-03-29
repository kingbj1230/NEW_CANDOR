from routes_bootstrap import bind_core, runtime_error_response

bind_core(globals())

PUBLIC_SUPABASE_ANON_FALLBACK = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InR4dW1wa2doc2tnaXByd3FwaWdnIiwicm9sZSI6ImFub24iLCJpYXQiOjE3Njc3NzU1MDksImV4cCI6MjA4MzM1MTUwOX0."
    "kpChb4rlwOU_q8_q9DMn_0ZbOizhmwsjl4rjA9ZCQWk"
)


def _public_supabase_anon_key():
    # Legacy environments may miss SUPABASE_ANON_KEY while frontend OAuth still needs a public key.
    return str(SUPABASE_ANON_KEY or PUBLIC_SUPABASE_ANON_FALLBACK).strip()


@app.route("/auth/callback", methods=["GET"])
def auth_callback_page():
    return render_template(
        "auth_callback.html",
        supabase_url=SUPABASE_URL,
        supabase_anon_key=_public_supabase_anon_key(),
        redirect_path="/",
        debug_mode=DEBUG_MODE,
    )


@app.route("/auth/login", methods=["POST"])
def auth_login():
    if _is_rate_limited("auth_login", AUTH_LOGIN_RATE_LIMIT_PER_MINUTE, window_seconds=60):
        return jsonify({"error": "too many login attempts"}), 429

    payload = request.get_json(silent=True) or {}
    access_token = str(payload.get("access_token") or "").strip()
    if not access_token:
        access_token = _extract_bearer_token(request.headers.get("Authorization"))
    legacy_user_id = str(payload.get("user_id") or "").strip()
    legacy_email = str(payload.get("email") or "").strip()

    user_id = ""
    email = ""
    if access_token:
        try:
            user = _fetch_supabase_user(access_token)
            user_id = str(user.get("id") or "").strip()
            email = str(user.get("email") or "").strip()
        except PermissionError:
            session.clear()
            return jsonify({"error": "invalid access token"}), 401
        except RuntimeError as exc:
            if ALLOW_INSECURE_LOCAL_LOGIN_FALLBACK and legacy_user_id and legacy_email:
                app.logger.warning("auth_login token verification failed; using local fallback in non-production mode: %s", exc)
                user_id = legacy_user_id
                email = legacy_email
            else:
                return jsonify({"error": "authentication provider unavailable"}), 503
    else:
        if ALLOW_INSECURE_LOCAL_LOGIN_FALLBACK and legacy_user_id and legacy_email:
            app.logger.warning("auth_login using legacy payload fallback without access_token")
            user_id = legacy_user_id
            email = legacy_email
        else:
            return jsonify({"error": "access_token is required"}), 400

    if not user_id or not email:
        session.clear()
        return jsonify({"error": "invalid auth payload"}), 401

    _clear_admin_session_cache()
    session.clear()
    session["user_id"] = user_id
    session["email"] = email
    session["last_activity_ts"] = int(datetime.now(timezone.utc).timestamp())
    session.permanent = True

    try:
        ensure_user_profile(user_id, email)
        is_admin = bool(_is_admin(user_id))
        _set_admin_session_cache(user_id, is_admin)
    except Exception as exc:
        app.logger.exception("Failed to ensure user_profiles row: %s", exc)
        _set_admin_session_cache(user_id, False)

    return jsonify({"ok": True}), 200


@app.route("/auth/logout", methods=["POST"])
def auth_logout():
    _clear_admin_session_cache()
    session.clear()
    return jsonify({"ok": True}), 200


@app.route("/auth/activity", methods=["POST"])
def auth_activity():
    if not _session_user_id():
        return jsonify({"error": "login required"}), 401
    session["last_activity_ts"] = int(datetime.now(timezone.utc).timestamp())
    session.permanent = True
    return jsonify({"ok": True}), 200


@app.route("/auth/session", methods=["GET"])
def auth_session():
    uid = _session_user_id()
    email = str(session.get("email") or "").strip()
    is_admin = _session_is_admin() if uid else False
    return jsonify(
        {
            "logged_in": bool(uid),
            "user_id": uid or None,
            "email": email or None,
            "is_admin": is_admin,
        }
    ), 200
