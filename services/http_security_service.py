from urllib import parse

from flask.sessions import SecureCookieSessionInterface


class PublicApiCacheSessionInterface(SecureCookieSessionInterface):
    """Keep explicitly public API responses cacheable at the CDN.

    Flask adds "Vary: Cookie" whenever the session was accessed, even for an
    anonymous request (our public API routes check the session for admin mode).
    Vercel's CDN refuses to store any response whose Vary names Cookie, so for
    responses we already marked public with s-maxage (anonymous public GET
    only) strip Cookie back out of Vary after Flask saves the session.
    """

    def save_session(self, app, session, response):
        super().save_session(app, session, response)
        cache_control = str(response.headers.get("Cache-Control") or "").lower()
        if "public" not in cache_control or "s-maxage=" not in cache_control:
            return
        vary = str(response.headers.get("Vary") or "")
        parts = [
            part.strip()
            for part in vary.split(",")
            if part.strip() and part.strip().lower() != "cookie"
        ]
        if parts:
            response.headers["Vary"] = ", ".join(parts)
        else:
            response.headers.pop("Vary", None)


def normalize_origin(raw_url):
    text = str(raw_url or "").strip()
    if not text:
        return ""
    parsed = parse.urlparse(text)
    scheme = str(parsed.scheme or "").lower()
    netloc = str(parsed.netloc or "").strip().lower()
    if scheme not in {"http", "https"} or not netloc:
        return ""
    return f"{scheme}://{netloc}"


def request_origin(host_url):
    origin = normalize_origin(host_url)
    return origin.rstrip("/")


def trusted_origins(host_url, configured_origins):
    trusted = {request_origin(host_url)}
    for origin in configured_origins or []:
        normalized = normalize_origin(origin)
        if normalized:
            trusted.add(normalized)
    return trusted


def request_is_https(*, request_is_secure, x_forwarded_proto):
    if request_is_secure:
        return True
    x_proto = str(x_forwarded_proto or "").split(",")[0].strip().lower()
    return x_proto == "https"


def should_check_origin(*, csrf_origin_check, method, path):
    if not csrf_origin_check:
        return False
    if str(method or "").upper() not in {"POST", "PUT", "PATCH", "DELETE"}:
        return False
    if str(path or "").startswith("/static/"):
        return False
    return True


def origin_allowed(value, trusted_origin_values):
    normalized = normalize_origin(value)
    if not normalized:
        return False
    return normalized in set(trusted_origin_values or [])


def append_vary(response, token):
    current = str(response.headers.get("Vary") or "").strip()
    parts = [part.strip() for part in current.split(",") if part.strip()] if current else []
    if token not in parts:
        parts.append(token)
    if parts:
        response.headers["Vary"] = ", ".join(parts)


def set_no_store_cache_headers(response):
    response.headers["Cache-Control"] = "private, no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"


def is_sensitive_cache_path(path, path_prefixes):
    text = str(path or "")
    for prefix in path_prefixes or []:
        prefix_text = str(prefix or "")
        if not prefix_text:
            continue
        if prefix_text.endswith("/"):
            if text.startswith(prefix_text) or text == prefix_text.rstrip("/"):
                return True
        elif text == prefix_text or text.startswith(prefix_text + "/"):
            return True
    return False


def apply_cache_policy(
    response,
    *,
    method,
    path,
    endpoint,
    status_code,
    query_v,
    has_user_session,
    response_mimetype,
    sensitive_prefixes,
    static_versioned_max_age_seconds,
    static_default_max_age_seconds,
    public_page_cache_max_age_seconds,
    public_page_cache_s_maxage_seconds,
    public_api_cache_paths=(),
    public_api_cache_path_prefixes=(),
    public_api_cache_s_maxage_seconds=0,
    public_api_cache_swr_seconds=0,
    public_page_cache_swr_seconds=0,
):
    if str(method or "").upper() not in {"GET", "HEAD"} or int(status_code or 200) >= 400:
        set_no_store_cache_headers(response)
        return response

    if endpoint == "static" or str(path or "").startswith("/static/"):
        if query_v:
            response.headers["Cache-Control"] = (
                f"public, max-age={int(static_versioned_max_age_seconds)}, immutable"
            )
        else:
            response.headers["Cache-Control"] = (
                f"public, max-age={int(static_default_max_age_seconds)}"
            )
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
        append_vary(response, "Accept-Encoding")
        return response

    # Only anonymous public GETs of the selected public data APIs may be cached
    # by shared caches (Vercel CDN). Admin/authenticated responses and every
    # other /api/ endpoint keep the existing no-store policy.
    normalized_path = str(path or "")
    is_public_api_path = normalized_path in set(public_api_cache_paths or []) or any(
        prefix and normalized_path.startswith(prefix)
        for prefix in (public_api_cache_path_prefixes or ())
    )
    if (
        is_public_api_path
        and not bool(has_user_session)
        and int(public_api_cache_s_maxage_seconds or 0) > 0
    ):
        cache_parts = [
            "public",
            "max-age=0",
            f"s-maxage={int(public_api_cache_s_maxage_seconds)}",
        ]
        cdn_parts = [
            "public",
            f"s-maxage={int(public_api_cache_s_maxage_seconds)}",
        ]
        if int(public_api_cache_swr_seconds or 0) > 0:
            swr_part = f"stale-while-revalidate={int(public_api_cache_swr_seconds)}"
            cache_parts.append(swr_part)
            cdn_parts.append(swr_part)
        response.headers["Cache-Control"] = ", ".join(cache_parts)
        # Vercel consumes s-maxage/stale-while-revalidate from Cache-Control only
        # and strips them before the browser sees the response. Repeating the
        # CDN policy in CDN-Cache-Control makes Vercel forward Cache-Control as
        # is (so the live headers stay verifiable) and lets other shared caches
        # honor the same TTLs. Browsers keep max-age=0 from Cache-Control.
        response.headers["CDN-Cache-Control"] = ", ".join(cdn_parts)
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
        # Do not add Vary: Cookie here. Vercel's CDN refuses to store responses
        # whose Vary names Cookie (x-vercel-cache: MISS vary_key_denied:cookie),
        # so the public CDN cache would never be used. Authenticated/admin
        # requests still receive no-store from the branch below when they
        # reach the origin.
        return response

    if is_sensitive_cache_path(path, sensitive_prefixes) or bool(has_user_session):
        set_no_store_cache_headers(response)
        append_vary(response, "Cookie")
        return response

    if response_mimetype == "text/html":
        cache_parts = [f"public, max-age={int(public_page_cache_max_age_seconds)}"]
        if int(public_page_cache_s_maxage_seconds) > 0:
            cache_parts.append(f"s-maxage={int(public_page_cache_s_maxage_seconds)}")
            cdn_parts = ["public", f"s-maxage={int(public_page_cache_s_maxage_seconds)}"]
            page_swr = int(public_page_cache_swr_seconds or 0)
            if page_swr > 0:
                cache_parts.append(f"stale-while-revalidate={page_swr}")
                cdn_parts.append(f"stale-while-revalidate={page_swr}")
            response.headers["CDN-Cache-Control"] = ", ".join(cdn_parts)
        response.headers["Cache-Control"] = ", ".join(cache_parts)
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
        append_vary(response, "Accept-Encoding")
        return response

    set_no_store_cache_headers(response)
    return response


def build_csp_header(
    nonce,
    *,
    allow_frame_embed,
    is_production,
    csp_report_uri,
    supabase_url,
    allow_ga4=False,
):
    # AdSense preparation: allow only Google's ad script/frame/connect
    # hosts. Google's preferred strict-CSP mode is nonce-based, so when
    # the ad tag is inserted it must also carry the page nonce; these
    # host entries keep the current host-allowlist policy working until
    # then without opening script-src to arbitrary origins.
    # AdSense also loads resources from these hosts: ad iframes and
    # creatives (*.googlesyndication.com, *.doubleclick.net), ad requests
    # (adservice.google.com), ad traffic quality checks
    # (ep1/ep2.adtrafficquality.google) and the funding choices CMP
    # (fundingchoicesmessages.google.com). They are listed explicitly per
    # directive instead of using 'strict-dynamic', which would break the
    # existing 'self' and jsDelivr scripts.
    adsense_hosts = [
        "https://*.googlesyndication.com",
        "https://*.doubleclick.net",
        "https://adservice.google.com",
        "https://ep1.adtrafficquality.google",
        "https://ep2.adtrafficquality.google",
        "https://fundingchoicesmessages.google.com",
    ]
    script_parts = [
        "'self'",
        # Vercel Web Analytics queue snippet (inline, identical in layout
        # and static pages which cannot carry a per-request nonce).
        "'sha256-qA1xVLVZZkhsh2h8PEraeZsQhOHWWH9fm/J8tFPbbXg='",
        "https://cdn.jsdelivr.net",
        "https://pagead2.googlesyndication.com",
        *adsense_hosts,
    ]
    if nonce:
        script_parts.append(f"'nonce-{nonce}'")

    connect_parts = [
        "'self'",
        "https://*.supabase.co",
        "wss://*.supabase.co",
        "https://pagead2.googlesyndication.com",
        "https://googleads.g.doubleclick.net",
        *adsense_hosts,
    ]
    if allow_ga4:
        # Analytics-only origins on consent-eligible pages; no Ads scopes added.
        script_parts.append("https://www.googletagmanager.com")
        connect_parts.extend(["https://*.google-analytics.com", "https://*.analytics.google.com", "https://www.googletagmanager.com"])
    supabase_origin = normalize_origin(supabase_url)
    if supabase_origin:
        connect_parts.append(supabase_origin)

    frame_parts = [
        "'self'",
        # AdSense tries to frame https://www.google.com/ on every page (live
        # console: "Framing 'https://www.google.com/' violates ... frame-src").
        # Allow only that exact origin in frame-src; script-src/connect-src
        # stay unchanged.
        "https://www.google.com",
        "https://googleads.g.doubleclick.net",
        "https://tpc.googlesyndication.com",
        "https://pagead2.googlesyndication.com",
        *adsense_hosts,
    ]

    frame_ancestors = "'self'" if allow_frame_embed else "'none'"
    directives = [
        "default-src 'self'",
        "base-uri 'self'",
        "object-src 'none'",
        f"frame-ancestors {frame_ancestors}",
        "img-src 'self' data: https:",
        "font-src 'self' data: https://fonts.gstatic.com https://cdn.jsdelivr.net",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net",
        f"script-src {' '.join(script_parts)}",
        f"connect-src {' '.join(connect_parts)}",
        f"frame-src {' '.join(frame_parts)}",
        "form-action 'self'",
        "manifest-src 'self'",
        "worker-src 'self' blob:",
    ]
    if is_production:
        directives.append("upgrade-insecure-requests")
    if csp_report_uri:
        directives.append(f"report-uri {csp_report_uri}")
    return "; ".join(directives)
