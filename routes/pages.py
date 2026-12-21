from flask import Response

from routes_bootstrap import bind_core

bind_core(globals())

# Public discovery files for search engines and ad review. Keep this list
# to finished public pages; account/admin/registration screens stay out.
_PUBLIC_SITEMAP_PATHS = (
    "/",
    "/politicians",
    "/promises",
    "/progress",
    "/static/pages/about.html",
    "/static/pages/privacy.html",
    "/static/pages/contact.html",
    "/static/pages/terms.html",
)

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


@app.get("/robots.txt")
def robots_txt():
    body = "\n".join(
        [
            "User-agent: *",
            "Allow: /",
            "Disallow: /admin/",
            "Disallow: /api/",
            "Disallow: /auth/",
            "Disallow: /candidate",
            "Disallow: /election",
            "Disallow: /login",
            "Disallow: /mypage",
            "Disallow: /pledge",
            "",
            "Sitemap: https://www.candora.kr/sitemap.xml",
            "",
        ]
    )
    return Response(body, mimetype="text/plain")


@app.get("/sitemap.xml")
def sitemap_xml():
    urls = "\n".join(
        f"  <url><loc>https://www.candora.kr{path}</loc></url>"
        for path in _PUBLIC_SITEMAP_PATHS
    )
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}\n"
        "</urlset>\n"
    )
    return Response(body, mimetype="application/xml")


@app.get("/ads.txt")
def ads_txt():
    # No publisher ID exists yet. A comment-only file is valid ads.txt
    # syntax and authorizes no sellers; replace it with the real
    # google.com seller record when AdSense is approved.
    body = "# AdSense publisher record will be added after approval.\n"
    return Response(body, mimetype="text/plain")
