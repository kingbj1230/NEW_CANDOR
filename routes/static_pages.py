from routes_bootstrap import bind_core, runtime_error_response

bind_core(globals())

@app.route("/admin/static-pages", methods=["GET", "POST"])
@login_required
def static_pages_admin_page():
    if not _session_is_admin(strict=True):
        abort(404)

    page_key = (request.values.get("page") or "about").strip().lower()
    if page_key not in EDITABLE_STATIC_PAGES:
        page_key = "about"

    save_message = None
    save_error = None
    content = _read_static_page(page_key)

    if request.method == "POST":
        submitted_content = request.form.get("content", "")
        try:
            _write_static_page(page_key, submitted_content)
            content = submitted_content
            save_message = "저장되었습니다. 새로고침하면 사이트에 즉시 반영됩니다."
        except Exception as exc:
            app.logger.exception("Failed to update static page: %s", exc)
            content = submitted_content
            save_error = f"저장 실패: {exc}"

    return render_template(
        "static_pages_admin.html",
        page_key=page_key,
        page_options=EDITABLE_STATIC_PAGES,
        content=content,
        save_message=save_message,
        save_error=save_error,
    )

