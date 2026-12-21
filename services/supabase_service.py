import http.client
import json
import threading
from urllib import error as urlerror
from urllib import parse, request as urlrequest


# urllib opens a new TCP/TLS connection per request. Reusing one connection
# per host/thread keeps keep-alive between the several Supabase calls a single
# API request makes (and between warm serverless invocations).
_connection_local = threading.local()
_SUPABASE_TIMEOUT_SECONDS = 10


def _thread_connections():
    connections = getattr(_connection_local, "connections", None)
    if connections is None:
        connections = {}
        _connection_local.connections = connections
    return connections


def _get_connection(scheme, host, port, timeout):
    connections = _thread_connections()
    key = (scheme, host, port)
    connection = connections.get(key)
    if connection is None:
        if scheme == "https":
            connection = http.client.HTTPSConnection(host, port=port, timeout=timeout)
        elif scheme == "http":
            connection = http.client.HTTPConnection(host, port=port, timeout=timeout)
        else:
            raise RuntimeError(f"Supabase request failed (network): unsupported scheme {scheme}")
        connections[key] = connection
    return connection


def _drop_connection(scheme, host, port):
    connections = getattr(_connection_local, "connections", None)
    if not connections:
        return
    connection = connections.pop((scheme, host, port), None)
    if connection is not None:
        try:
            connection.close()
        except Exception:
            pass


def build_supabase_headers(service_role_key, extra_headers=None):
    if not service_role_key:
        raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY (or SUPABASE_SERVICE_KEY) is not configured.")

    headers = {
        "apikey": service_role_key,
        "Authorization": f"Bearer {service_role_key}",
        "Content-Type": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)
    return headers


def supabase_request(
    method,
    table,
    *,
    rest_base,
    service_role_key,
    query_params=None,
    payload=None,
    extra_headers=None,
    invalidate_cache_cb=None,
):
    if str(method or "").upper() in {"POST", "PATCH", "DELETE"} and callable(invalidate_cache_cb):
        invalidate_cache_cb()
    query = f"?{parse.urlencode(query_params)}" if query_params else ""
    url = f"{str(rest_base or '').rstrip('/')}/{table}{query}"
    body = None if payload is None else json.dumps(payload).encode("utf-8")

    method_upper = str(method or "").upper()
    headers = build_supabase_headers(service_role_key, extra_headers)
    headers.setdefault("Connection", "keep-alive")

    parsed = parse.urlparse(url)
    scheme = str(parsed.scheme or "https").lower()
    host = parsed.hostname or ""
    port = parsed.port or (443 if scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    # A pooled connection may have been closed by the server while idle; GET/HEAD
    # are safe to retry once on a fresh connection. Writes are not retried.
    max_attempts = 2 if method_upper in {"GET", "HEAD"} else 1
    last_error = None
    for attempt in range(max_attempts):
        connection = _get_connection(scheme, host, port, _SUPABASE_TIMEOUT_SECONDS)
        try:
            connection.request(method_upper, path, body=body, headers=headers)
            response = connection.getresponse()
            status = response.status
            raw = response.read().decode("utf-8")
            if status >= 400:
                raise RuntimeError(f"Supabase request failed ({status}): {raw}")
            return json.loads(raw) if raw else None
        except RuntimeError:
            raise
        except (http.client.HTTPException, OSError) as exc:
            last_error = exc
            _drop_connection(scheme, host, port)
            if attempt + 1 >= max_attempts:
                raise RuntimeError(f"Supabase request failed (network): {exc}") from exc
    raise RuntimeError(f"Supabase request failed (network): {last_error}") from last_error


def supabase_insert_returning(table, payload, *, supabase_request_fn):
    rows = supabase_request_fn(
        "POST",
        table,
        payload=payload,
        extra_headers={"Prefer": "return=representation"},
    ) or []
    if isinstance(rows, list) and rows:
        return rows[0]
    if isinstance(rows, dict):
        return rows
    raise RuntimeError(f"Failed to insert row in {table}")


def upload_to_supabase_storage(
    bucket,
    object_path,
    content_bytes,
    content_type,
    *,
    storage_base,
    service_role_key,
):
    encoded_path = parse.quote(object_path, safe="/")
    storage_root = str(storage_base or "").rstrip("/")
    url = f"{storage_root}/object/{bucket}/{encoded_path}"
    req = urlrequest.Request(
        url=url,
        data=content_bytes,
        headers=build_supabase_headers(
            service_role_key,
            {
                "Content-Type": content_type or "application/octet-stream",
                "x-upsert": "true",
            },
        ),
        method="POST",
    )
    try:
        with urlrequest.urlopen(req, timeout=20):
            pass
    except urlerror.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Supabase storage upload failed ({exc.code}): {detail}") from exc
    except urlerror.URLError as exc:
        raise RuntimeError(f"Supabase storage upload failed (network): {exc}") from exc

    return f"{storage_root}/object/public/{bucket}/{encoded_path}"


def supabase_get_with_select_fallback(
    table,
    query_params,
    select_candidates,
    *,
    supabase_request_fn,
    is_missing_relation_runtime_error_fn,
    is_missing_column_runtime_error_fn,
):
    base_query = dict(query_params or {})
    last_missing_column_error = None
    include_order_options = [True]
    if "order" in base_query:
        include_order_options.append(False)

    for include_order in include_order_options:
        for select_text in select_candidates or []:
            current_query = dict(base_query)
            if not include_order:
                current_query.pop("order", None)
            current_query["select"] = select_text
            try:
                return supabase_request_fn("GET", table, query_params=current_query) or []
            except RuntimeError as exc:
                if callable(is_missing_relation_runtime_error_fn) and is_missing_relation_runtime_error_fn(exc):
                    return []
                if callable(is_missing_column_runtime_error_fn) and is_missing_column_runtime_error_fn(exc):
                    last_missing_column_error = exc
                    continue
                raise

    if last_missing_column_error:
        raise last_missing_column_error
    return []
