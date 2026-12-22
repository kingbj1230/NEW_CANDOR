from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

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
    "/elections",
    "/static/pages/about.html",
    "/static/pages/privacy.html",
    "/static/pages/contact.html",
    "/static/pages/terms.html",
)

_SITEMAP_SITE_ORIGIN = "https://www.candora.kr"
_SITEMAP_POLITICIAN_IDS_CACHE_KEY = "sitemap_politician_ids:public"
_SITEMAP_POLITICIAN_LIST_CACHE_KEY = "api_politicians:public"
_SITEMAP_INVALID_IDS = {"undefined", "null", "none", "nan"}


def _sitemap_politician_ids_from_rows(rows):
    ids = []
    seen = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        candidate_id = str(row.get("id") or "").strip()
        if not candidate_id or candidate_id.lower() in _SITEMAP_INVALID_IDS or candidate_id in seen:
            continue
        seen.add(candidate_id)
        ids.append(candidate_id)
    return ids


def _sitemap_politician_ids():
    """Public politician detail ids for sitemap.xml.

    Reuses the /api/politicians server cache when present, otherwise reads the
    public candidates list. Any failure returns an empty list so the sitemap
    still answers 200 with at least the static public URLs.
    """
    try:
        cached_ids = _cache_get(_SITEMAP_POLITICIAN_IDS_CACHE_KEY)
        if isinstance(cached_ids, list):
            return [str(value) for value in cached_ids if str(value or "").strip()]

        cached_list = _cache_get(_SITEMAP_POLITICIAN_LIST_CACHE_KEY)
        rows = cached_list.get("politicians") if isinstance(cached_list, dict) else None
        if not isinstance(rows, list):
            rows = _supabase_request(
                "GET",
                "candidates",
                query_params={"select": "id,name", "order": "name.asc", "limit": "500"},
            ) or []

        ids = _sitemap_politician_ids_from_rows(rows)
        if ids:
            _cache_set(_SITEMAP_POLITICIAN_IDS_CACHE_KEY, ids, ttl_seconds=PUBLIC_API_CACHE_TTL_SECONDS)
        return ids
    except Exception as exc:
        app.logger.warning("sitemap politician ids unavailable; serving static URLs only: %s", exc)
        return []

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

@app.route("/elections")
def elections_page():
    return render_template("elections.html")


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
            "Allow: /elections",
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
    entries = [
        f"  <url><loc>{xml_escape(_SITEMAP_SITE_ORIGIN + path)}</loc></url>"
        for path in _PUBLIC_SITEMAP_PATHS
    ]
    for candidate_id in _sitemap_politician_ids():
        loc = f"{_SITEMAP_SITE_ORIGIN}/politicians/{quote(candidate_id, safe='')}"
        entries.append(f"  <url><loc>{xml_escape(loc)}</loc></url>")
    urls = "\n".join(entries)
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
