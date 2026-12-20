from routes_bootstrap import bind_core

bind_core(globals())

@app.get("/healthz")
def healthz():
    return jsonify({"ok": True, "time": _now_iso()}), 200

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/login", methods=["GET", "POST"])
def login_page():
    if request.method == "POST":
        # The login form is handled by Supabase JS. If a native POST ever lands
        # here (e.g. before scripts load), drop the body and redirect to a clean
        # GET URL so credentials never stay in the address bar or history.
        return redirect("/login", code=303)
    return render_template("login.html")

@app.route("/mypage")
@login_required
def mypage():
    return render_template("mypage.html")

@app.route("/hall-of-fame")
def hall_of_fame_page():
    return render_template("hall_of_fame.html")


@app.route("/pledge/paste-guide")
def pledge_paste_guide_page():
    return render_template("pledge_paste_guide.html")
