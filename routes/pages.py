from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

import re

from flask import Response

from routes_bootstrap import bind_core
from services import public_visibility_service as _public_visibility_service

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
    "/methodology",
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


def _sitemap_fetch_rows(table, select_candidates, query_params=None):
    """GET rows trying newer select lists first so a missing column never breaks the sitemap."""
    for select_text in select_candidates:
        params = dict(query_params or {})
        params["select"] = select_text
        try:
            return _supabase_request("GET", table, query_params=params) or []
        except RuntimeError as exc:
            if _is_missing_column_runtime_error(exc):
                continue
            raise
    return []


def _sitemap_fetch_all_rows(table, select_candidates, query_params=None, *, page_size=1000, max_pages=200):
    """Page through PostgREST with limit/offset so the 1000 row cap never truncates."""
    base = dict(query_params or {})
    base.pop("limit", None)
    rows = []
    offset = 0
    size = max(1, int(page_size or 1))
    for _ in range(max(1, int(max_pages or 1))):
        params = dict(base)
        params["limit"] = str(size)
        params["offset"] = str(offset)
        page = _sitemap_fetch_rows(table, select_candidates, params) or []
        if isinstance(page, dict):
            page = [page]
        if not page:
            break
        rows.extend(page)
        if len(page) < size:
            break
        offset += len(page)
    return rows


def _sitemap_election_type_map(link_rows):
    """election_id(str) -> election_type for candidate_election links.

    Links without an election_id (legacy rows / fixtures) are absent from the
    map and treated as the default 대통령 type by the visibility helper.
    """
    election_ids = []
    for row in link_rows or []:
        if not isinstance(row, dict):
            continue
        election_id = row.get("election_id")
        if election_id is None:
            continue
        if str(election_id) not in [str(value) for value in election_ids]:
            election_ids.append(election_id)
    if not election_ids:
        return {}
    rows = _sitemap_fetch_rows(
        "elections",
        ["id,election_type", "id"],
        {"id": _to_in_filter(election_ids), "limit": "5000"},
    )
    return {
        str(row.get("id")): row.get("election_type")
        for row in rows
        if isinstance(row, dict) and row.get("id") is not None
    }


def _sitemap_link_is_public(link, election_type_by_election_id, allowed_election_types):
    election_id = (link or {}).get("election_id")
    election_type = (
        election_type_by_election_id.get(str(election_id)) if election_id is not None else None
    )
    return _public_visibility_service.is_election_type_allowed(election_type, allowed_election_types)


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
        used_cached_list = isinstance(rows, list)
        if not used_cached_list:
            rows = _sitemap_fetch_all_rows(
                "candidates",
                ["id,name"],
                {"order": "name.asc,id.asc"},
            ) or []

        ids = _sitemap_politician_ids_from_rows(rows)
        if not used_cached_list:
            # The cached /api/politicians list is already visibility-filtered;
            # a direct candidates read still needs the election-type guard.
            links = _sitemap_fetch_all_rows(
                "candidate_elections",
                ["id,candidate_id,election_id", "id,candidate_id"],
                {"order": "id.asc"},
            )
            all_links = [row for row in links if isinstance(row, dict)]
            if all_links:
                election_type_by_election_id = _sitemap_election_type_map(all_links)
                allowed_election_types = _public_visibility_service.public_allowed_election_types()
                linked_ids = {
                    str(row.get("candidate_id")) for row in all_links if row.get("candidate_id") is not None
                }
                visible_ids = {
                    str(row.get("candidate_id"))
                    for row in all_links
                    if row.get("candidate_id") is not None
                    and _sitemap_link_is_public(row, election_type_by_election_id, allowed_election_types)
                }
                ids = [cid for cid in ids if cid not in linked_ids or cid in visible_ids]
        if ids:
            _cache_set(_SITEMAP_POLITICIAN_IDS_CACHE_KEY, ids, ttl_seconds=PUBLIC_API_CACHE_TTL_SECONDS)
        return ids
    except Exception as exc:
        app.logger.warning("sitemap politician ids unavailable; serving static URLs only: %s", exc)
        return []


_SITEMAP_PLEDGE_IDS_CACHE_KEY = "sitemap_winner_pledge_ids:public"


def _sitemap_winner_pledge_ids():
    """Winner pledge detail ids for sitemap.xml (당선자 공약부터).

    Joins pledges to candidate_elections on result containing 당선.
    Any failure returns an empty list so the sitemap still answers 200.
    """
    try:
        cached_ids = _cache_get(_SITEMAP_PLEDGE_IDS_CACHE_KEY)
        if isinstance(cached_ids, list):
            return [str(value) for value in cached_ids if str(value or "").strip()]
        links = _sitemap_fetch_all_rows(
            "candidate_elections",
            ["id,election_id,result", "id,result"],
            {"order": "id.asc"},
        )
        election_type_by_election_id = _sitemap_election_type_map(links)
        allowed_election_types = _public_visibility_service.public_allowed_election_types()
        winner_link_ids = {
            row.get("id")
            for row in links
            if isinstance(row, dict)
            and "당선" in str(row.get("result") or "")
            and _sitemap_link_is_public(row, election_type_by_election_id, allowed_election_types)
        }
        if not winner_link_ids:
            return []
        pledges = _sitemap_fetch_all_rows(
            "pledges",
            ["id,candidate_election_id,status"],
            {
                "order": "id.asc",
                "status": "not.in.(hidden,deleted)",
            },
        )
        ids = []
        seen = set()
        for row in pledges:
            if not isinstance(row, dict):
                continue
            if row.get("candidate_election_id") not in winner_link_ids:
                continue
            if str(row.get("status") or "").lower() in {"hidden", "deleted"}:
                continue
            pledge_id = str(row.get("id") or "").strip()
            if not pledge_id or pledge_id.lower() in _SITEMAP_INVALID_IDS or pledge_id in seen:
                continue
            seen.add(pledge_id)
            ids.append(pledge_id)
        if ids:
            _cache_set(_SITEMAP_PLEDGE_IDS_CACHE_KEY, ids, ttl_seconds=PUBLIC_API_CACHE_TTL_SECONDS)
        return ids
    except Exception as exc:
        app.logger.warning("sitemap pledge ids unavailable; serving without pledge URLs: %s", exc)
        return []


_SITEMAP_KST = timezone(timedelta(hours=9))
_SITEMAP_ENTRIES_CACHE_KEY = "sitemap_public_entries:public"
_SITEMAP_ISODATE_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s](.+))?$"
)


def _sitemap_date_only(value):
    """Return an honest YYYY-MM-DD (KST) for a DB date/timestamp, else ""."""
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    match = _SITEMAP_ISODATE_RE.match(text)
    if not match:
        return ""
    year, month, day, rest = match.groups()
    try:
        if rest:
            iso = text[:-1] + "+00:00" if text.endswith("Z") else text
            parsed = datetime.fromisoformat(iso)
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(_SITEMAP_KST)
            return parsed.date().isoformat()
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return ""


def _sitemap_latest_date(*values):
    dates = [text for text in (_sitemap_date_only(value) for value in values) if text]
    return max(dates) if dates else ""


def _sitemap_public_entries():
    """Sitemap entries with real DB lastmod dates.

    Politician pages take the newest updated_at/created_at across the candidate,
    their candidate_elections and their pledges (evaluation saves also bump
    pledges.updated_at). Pledge pages use the pledge's own updated_at/created_at.
    Rows without any date stay without <lastmod> instead of inventing one.
    Returns None on DB failure so the caller falls back to the ids-only caches.
    """
    cached = _cache_get(_SITEMAP_ENTRIES_CACHE_KEY)
    if (
        isinstance(cached, dict)
        and isinstance(cached.get("politicians"), list)
        and isinstance(cached.get("pledges"), list)
    ):
        return cached["politicians"], cached["pledges"]

    try:
        candidates = _sitemap_fetch_all_rows(
            "candidates",
            ["id,updated_at,created_at", "id,created_at", "id"],
            {"order": "name.asc,id.asc"},
        )
        links = _sitemap_fetch_all_rows(
            "candidate_elections",
            [
                "id,candidate_id,election_id,result,updated_at,created_at",
                "id,candidate_id,election_id,result,created_at",
                "id,candidate_id,election_id,result",
                "id,candidate_id,result,updated_at,created_at",
                "id,candidate_id,result,created_at",
                "id,candidate_id,result",
                "id,result",
            ],
            {"order": "id.asc"},
        )
        pledges = _sitemap_fetch_all_rows(
            "pledges",
            [
                "id,candidate_election_id,status,updated_at,created_at",
                "id,candidate_election_id,status,created_at",
                "id,candidate_election_id,status",
            ],
            {
                "order": "id.asc",
                "status": "not.in.(hidden,deleted)",
            },
        )
        election_type_by_election_id = _sitemap_election_type_map(links)
    except Exception as exc:
        app.logger.warning("sitemap entries unavailable; falling back to id lists: %s", exc)
        return None

    allowed_election_types = _public_visibility_service.public_allowed_election_types()
    all_links = [link for link in links if isinstance(link, dict)]
    visible_links = [
        link for link in all_links
        if _sitemap_link_is_public(link, election_type_by_election_id, allowed_election_types)
    ]
    linked_candidate_ids = {
        str(link.get("candidate_id")) for link in all_links if link.get("candidate_id") is not None
    }
    visible_candidate_ids = {
        str(link.get("candidate_id")) for link in visible_links if link.get("candidate_id") is not None
    }

    link_candidate = {}
    winner_link_ids = set()
    candidate_link_dates = {}
    for link in visible_links:
        link_id = link.get("id")
        if link_id is not None:
            if "당선" in str(link.get("result") or ""):
                winner_link_ids.add(link_id)
        candidate_id = str(link.get("candidate_id") or "").strip()
        if candidate_id:
            if link_id is not None:
                link_candidate[link_id] = candidate_id
            link_date = _sitemap_latest_date(link.get("updated_at"), link.get("created_at"))
            if link_date:
                candidate_link_dates[candidate_id] = max(
                    candidate_link_dates.get(candidate_id, ""), link_date
                )

    candidate_pledge_dates = {}
    winner_pledges = []
    seen_pledge_ids = set()
    for pledge in pledges:
        if not isinstance(pledge, dict):
            continue
        pledge_id = str(pledge.get("id") or "").strip()
        if not pledge_id or pledge_id.lower() in _SITEMAP_INVALID_IDS:
            continue
        status = str(pledge.get("status") or "").strip().lower()
        if status in {"hidden", "deleted"}:
            continue
        link_id = pledge.get("candidate_election_id")
        pledge_date = _sitemap_latest_date(pledge.get("updated_at"), pledge.get("created_at"))
        if link_id in winner_link_ids and pledge_id not in seen_pledge_ids:
            seen_pledge_ids.add(pledge_id)
            winner_pledges.append({"id": pledge_id, "lastmod": pledge_date})
        linked_candidate_id = link_candidate.get(link_id)
        if pledge_date and linked_candidate_id:
            candidate_pledge_dates[linked_candidate_id] = max(
                candidate_pledge_dates.get(linked_candidate_id, ""), pledge_date
            )

    candidate_rows = {}
    for row in candidates:
        if not isinstance(row, dict):
            continue
        candidate_id = str(row.get("id") or "").strip()
        if candidate_id:
            candidate_rows.setdefault(candidate_id, row)

    politician_entries = []
    for candidate_id in _sitemap_politician_ids_from_rows(candidates):
        if candidate_id in linked_candidate_ids and candidate_id not in visible_candidate_ids:
            # Public visibility guard: every election link of this politician
            # belongs to a non-public election type (e.g. 국회의원 only).
            continue
        row = candidate_rows.get(candidate_id) or {}
        lastmod = _sitemap_latest_date(
            row.get("updated_at"),
            row.get("created_at"),
            candidate_link_dates.get(candidate_id),
            candidate_pledge_dates.get(candidate_id),
        )
        politician_entries.append({"id": candidate_id, "lastmod": lastmod})

    payload = {"politicians": politician_entries, "pledges": winner_pledges}
    if politician_entries or winner_pledges:
        _cache_set(_SITEMAP_ENTRIES_CACHE_KEY, payload, ttl_seconds=PUBLIC_API_CACHE_TTL_SECONDS)
    return politician_entries, winner_pledges


def _sitemap_url_xml(loc, lastmod=""):
    lastmod_text = _sitemap_date_only(lastmod)
    lastmod_tag = f"<lastmod>{lastmod_text}</lastmod>" if lastmod_text else ""
    return f"  <url><loc>{xml_escape(loc)}</loc>{lastmod_tag}</url>"


@app.get("/healthz")
def healthz():
    return jsonify({"ok": True, "time": _now_iso()}), 200

@app.get("/favicon.ico")
def favicon_ico():
    from services.favicon import FAVICON_ICO

    response = Response(FAVICON_ICO, mimetype="image/x-icon")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


@app.get("/favicon.png")
def favicon_png():
    from services.favicon import FAVICON_PNG

    response = Response(FAVICON_PNG, mimetype="image/png")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


@app.get("/favicon.svg")
def favicon_svg():
    from services.favicon import FAVICON_SVG

    response = Response(FAVICON_SVG, mimetype="image/svg+xml")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


@app.get("/favicon-32x32.png")
def favicon_png_32():
    from services.favicon import FAVICON_PNG_32

    response = Response(FAVICON_PNG_32, mimetype="image/png")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


@app.get("/apple-touch-icon.png")
def apple_touch_icon_png():
    from services.favicon import APPLE_TOUCH_ICON_PNG

    response = Response(APPLE_TOUCH_ICON_PNG, mimetype="image/png")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


@app.get("/og-candora.png")
def og_candora_png():
    """OG share image as PNG (some crawlers ignore SVG og:images)."""
    from services.og_image import OG_CANDORA_PNG

    response = Response(OG_CANDORA_PNG, mimetype="image/png")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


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

@app.route("/promises/<pledge_id>")
def pledge_detail_page(pledge_id):
    # Shareable per-pledge URL. The page is server-rendered with the pledge
    # meta/summary (title, OG, initial HTML for crawlers before JS runs) using
    # the same loader/cache as GET /api/promises/<pledge_id>; the client script
    # still re-renders the full detail from the API once loaded.
    pledge_id = str(pledge_id or "").strip()
    load_failed = False
    try:
        is_admin = _session_is_admin()
    except Exception as exc:
        app.logger.warning("pledge_detail_page admin check failed: %s", exc)
        is_admin = False
    try:
        from routes import pledge as _pledge_routes

        payload = _pledge_routes._load_pledge_detail_payload(pledge_id, is_admin=is_admin)
    except Exception as exc:
        app.logger.warning(
            "pledge_detail_page SSR load failed; serving client shell: pledge_id=%s error=%s",
            pledge_id,
            exc,
        )
        payload = None
        load_failed = True

    if payload is None and not load_failed:
        # Invalid / missing / hidden / deleted pledge: 404 with noindex meta.
        return render_template(
            "pledge_detail.html",
            pledge_id=pledge_id,
            pledge_meta=None,
            pledge_not_found=True,
            page_title="공약을 찾을 수 없습니다",
            page_description=(
                "요청하신 공약을 찾을 수 없습니다. 삭제되었거나 비공개 처리된 공약일 수 있습니다."
            ),
            robots_noindex=True,
        ), 404

    pledge_meta = _build_pledge_ssr_meta(payload) if payload else None
    if pledge_meta:
        return render_template(
            "pledge_detail.html",
            pledge_id=pledge_id,
            pledge_meta=pledge_meta,
            pledge_not_found=False,
            page_title=_build_pledge_ssr_page_title(pledge_meta),
            page_description=pledge_meta["description"],
            robots_noindex=False,
        )

    # Temporary data failure: keep the previous JS-loaded shell so the page
    # still has a chance to load from the API on the client.
    return render_template(
        "pledge_detail.html",
        pledge_id=pledge_id,
        pledge_meta=None,
        pledge_not_found=False,
        page_title=_PLEDGE_SSR_DEFAULT_TITLE,
        page_description=_PLEDGE_SSR_DEFAULT_DESCRIPTION,
        robots_noindex=False,
    )


_PLEDGE_SSR_DEFAULT_TITLE = "공약 상세"
_PLEDGE_SSR_DEFAULT_DESCRIPTION = (
    "정치인의 공약 내용과 세부 항목별 이행 점수, 평가 근거 출처를 확인하세요. "
    "미평가 공약은 0점과 구분해 표시합니다."
)
_PLEDGE_SSR_RAW_LIMIT = 600
_PLEDGE_SSR_DESCRIPTION_LIMIT = 220
_PLEDGE_SSR_LEAF_LIMIT = 12


def _format_pledge_ssr_score(value):
    """0-5 score text matching the client (3.75, 4.0, 5.0)."""
    try:
        score = float(value)
    except (TypeError, ValueError):
        return ""
    text = f"{score:.2f}"
    if text.endswith("0"):
        text = text[:-1]
    return text


def _normalize_pledge_ssr_leaf_score(value):
    """Leaf progress_rate can be a 0-100 percentage or already 0-5."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    score = (number / 20.0) if number > 5 else number
    score = max(0.0, min(5.0, score))
    text = f"{score:.2f}"
    if text.endswith("0"):
        text = text[:-1]
    return text


def _clip_pledge_ssr_text(value, limit):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if limit <= 0 or len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def _collect_pledge_ssr_leaves(goals, limit):
    leaves = []
    total = 0

    def _walk(nodes, trail):
        nonlocal total
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            children = node.get("children") or []
            label = str(node.get("text") or node.get("name") or "").strip()
            if children:
                _walk(children, trail + ([label] if label else []))
                continue
            if not label:
                continue
            total += 1
            if len(leaves) >= limit:
                continue
            raw_rate = node.get("progress_rate")
            rate_text = "" if raw_rate is None else str(raw_rate).strip()
            score_text = _normalize_pledge_ssr_leaf_score(rate_text) if rate_text != "" else ""
            evaluated = bool(score_text)
            leaves.append(
                {
                    "text": label,
                    "trail": " › ".join(trail),
                    "evaluated": evaluated,
                    "score_label": f"{score_text}/5점" if evaluated else "미평가",
                }
            )

    _walk(goals if isinstance(goals, list) else [], [])
    return leaves, total


def _build_pledge_ssr_meta(payload):
    """Safe Jinja context for /promises/<pledge_id> initial HTML and meta."""
    pledge = (payload or {}).get("pledge")
    if not isinstance(pledge, dict):
        return None

    title = str(pledge.get("title") or "").strip() or "제목 없음"
    candidate = str(pledge.get("candidate_name") or "").strip()
    candidate_display = candidate or "정치인 정보 없음"
    election = str(pledge.get("election_title") or "").strip()
    party = str(pledge.get("party") or "").strip()
    result = str(pledge.get("result") or "").strip()
    district = str(pledge.get("district") or "").strip()
    category = str(pledge.get("category") or "").strip() or "미분류"

    try:
        evaluated_count = max(0, int(pledge.get("evaluated_count") or 0))
    except (TypeError, ValueError):
        evaluated_count = 0
    try:
        target_count = max(0, int(pledge.get("target_count") or 0))
    except (TypeError, ValueError):
        target_count = 0

    score = _format_pledge_ssr_score(pledge.get("progress_rate")) if evaluated_count > 0 else ""
    evaluated = evaluated_count > 0 and bool(score)
    label = " · ".join(part for part in (candidate, election) if part) or candidate_display

    if evaluated:
        stat_text = (
            f"{label} 공약 이행 평가 {score}/5점 "
            f"({evaluated_count}/{target_count}개 항목 평가)"
        )
        score_label = f"{score}/5점"
        score_note = (
            f"평가 대상 {target_count}개 중 {evaluated_count}개 평가. "
            "법률소비자연맹 방식 0~5점 단일 점수를 세부 이행항목별로 매긴 평균입니다."
        )
    else:
        stat_text = f"{label} 공약 (미평가, 대상 {target_count}개 항목)"
        score_label = "미평가"
        score_note = (
            f"아직 평가되지 않은 공약입니다. 0점과 다릅니다. 평가 대상 {target_count}개 항목."
        )

    raw_summary = _clip_pledge_ssr_text(pledge.get("raw_text"), _PLEDGE_SSR_RAW_LIMIT)
    description_source = f"{stat_text}. {raw_summary}" if raw_summary else stat_text
    description = _clip_pledge_ssr_text(description_source, _PLEDGE_SSR_DESCRIPTION_LIMIT)

    meta_line = " · ".join(
        part for part in (candidate_display, election, party, result, district) if part
    )

    leaf_rows, leaf_total = _collect_pledge_ssr_leaves(pledge.get("goals"), _PLEDGE_SSR_LEAF_LIMIT)

    candidate_id = str(pledge.get("candidate_id") or "").strip()
    if candidate_id:
        politician_url = f"/politicians/{quote(candidate_id, safe='')}"
        candidate_election_id = pledge.get("candidate_election_id")
        if candidate_election_id is not None and str(candidate_election_id).strip() != "":
            pledge_id_text = str(pledge.get("id") or "").strip()
            politician_url += (
                f"?ce={quote(str(candidate_election_id), safe='')}"
                f"&pledge={quote(pledge_id_text, safe='')}"
            )
    else:
        politician_url = "/politicians"

    return {
        "title": title,
        "candidate_name": candidate_display,
        "election_title": election,
        "category": category,
        "meta_line": meta_line,
        "description": description,
        "evaluated": evaluated,
        "score_label": score_label,
        "score_note": score_note,
        "evaluated_count": evaluated_count,
        "target_count": target_count,
        "raw_summary": raw_summary,
        "leaves": leaf_rows,
        "more_leaf_count": max(0, leaf_total - len(leaf_rows)),
        "source_count": len(pledge.get("sources") or []),
        "politician_url": politician_url,
    }


def _build_pledge_ssr_page_title(pledge_meta):
    title = str((pledge_meta or {}).get("title") or "").strip() or "제목 없음"
    candidate = str((pledge_meta or {}).get("candidate_name") or "").strip()
    election = str((pledge_meta or {}).get("election_title") or "").strip()
    page_title = f"{title} — {candidate}" if candidate else title
    if election:
        page_title += f" ({election})"
    return page_title


@app.route("/elections")
def elections_page():
    # Legacy public index retired; keep existing URLs working without the old UI.
    return redirect("/", code=302)


@app.route("/methodology")
def methodology_page():
    """How Candora scores pledges, the A+~D grade bands, source rules and limits."""
    return render_template("methodology.html")


@app.route("/scorecard")
def scorecard_page():
    """One-page scorecard view (rendered client-side from public APIs)."""
    return render_template("scorecard.html", scorecard_mode="scorecard")


@app.route("/compare")
def compare_page():
    """Head-to-head compare + SNS share card view (same template, compare mode)."""
    return render_template("scorecard.html", scorecard_mode="compare")


# Short policy URLs reviewers and visitors guess first; the canonical
# documents stay the static pages linked from the footer and sitemap.
_POLICY_PAGE_REDIRECTS = {
    "/about": "/static/pages/about.html",
    "/privacy": "/static/pages/privacy.html",
    "/terms": "/static/pages/terms.html",
    "/contact": "/static/pages/contact.html",
}


@app.route("/about")
@app.route("/privacy")
@app.route("/terms")
@app.route("/contact")
def policy_page_redirect():
    return redirect(_POLICY_PAGE_REDIRECTS[request.path], code=301)


@app.route("/hall-of-fame")
def hall_of_fame_page():
    return redirect("/", code=302)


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
    entries = [_sitemap_url_xml(_SITEMAP_SITE_ORIGIN + path) for path in _PUBLIC_SITEMAP_PATHS]
    public_entries = _sitemap_public_entries()
    if public_entries is not None:
        politician_entries, pledge_entries = public_entries
        for entry in pledge_entries:
            loc = f"{_SITEMAP_SITE_ORIGIN}/promises/{quote(entry['id'], safe='')}"
            entries.append(_sitemap_url_xml(loc, entry.get("lastmod")))
        for entry in politician_entries:
            loc = f"{_SITEMAP_SITE_ORIGIN}/politicians/{quote(entry['id'], safe='')}"
            entries.append(_sitemap_url_xml(loc, entry.get("lastmod")))
    else:
        for pledge_id in _sitemap_winner_pledge_ids():
            loc = f"{_SITEMAP_SITE_ORIGIN}/promises/{quote(pledge_id, safe='')}"
            entries.append(_sitemap_url_xml(loc))
        for candidate_id in _sitemap_politician_ids():
            loc = f"{_SITEMAP_SITE_ORIGIN}/politicians/{quote(candidate_id, safe='')}"
            entries.append(_sitemap_url_xml(loc))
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
    body = "google.com, pub-3089186928715025, DIRECT, f08c47fec0942fa0\n"
    return Response(body, mimetype="text/plain")
