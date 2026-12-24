"""Scope a listing restriction to one reviewed operation under the shared host lease."""

from sqlalchemy import text

ROUTE_HOLDS = frozenset({"CAPTCHA_REQUIRED", "ACCESS_DENIED"})
ACCESS_BLOCKS = ROUTE_HOLDS | {"AUTH_REQUIRED", "ROBOTS_DISALLOWED", "LEGAL_ACCESS_DENIED"}
HLL_REGISTER_KEY_PREFIX = "tenders-"
LEGACY_HLL_HOLD_PAGE_KEY = "verification:hll_listing"


def is_route_hold(code, http_status=None):
    # 401, proxy authentication and legal restrictions are never route clearances.
    return code in ROUTE_HOLDS and http_status in (None, 200, 403)


def latest_route_review_sql(page_alias, host_alias):
    # These are internal SQL aliases from the planner and worker.
    return f"""
        SELECT r.state,r.original_block_code,r.expires_at
        FROM portal_route_revalidations r
        WHERE r.host={host_alias}.host AND r.source_key={page_alias}.source_key
          AND r.page_key={page_alias}.page_key AND r.url={page_alias}.url
        ORDER BY r.started_at DESC,r.id DESC LIMIT 1
    """


def route_block_code_sql(page_alias="p", host_alias="h"):
    """The host gate takes precedence. Never use a historic review to bypass a fresh hold."""
    p, h = page_alias, host_alias
    listing_hold = blocked_resource_sql(host=f"{h}.host", url=f"{p}.url",
        method=f"scan_listing_method({p}.source_key,{p}.page_key)",
        page_key=f"{p}.page_key", source_key=f"{p}.source_key")
    return f"""coalesce(
        CASE WHEN {h}.block_code IN ('CAPTCHA_REQUIRED','ACCESS_DENIED') AND EXISTS (
            SELECT FROM ({latest_route_review_sql(p, h)}) latest
            WHERE latest.state='validated' AND latest.original_block_code={h}.block_code
              AND latest.expires_at>clock_timestamp()
        ) THEN NULL ELSE {h}.block_code END,
        {listing_hold}
    )"""


def route_access_sql(page_alias="p", host_alias="h"):
    return f"({route_block_code_sql(page_alias, host_alias)} IS NULL)"


def authorized_route(conn, *, host, source_key, page_key, url):
    return bool(conn.execute(f"""
        SELECT {route_access_sql()} FROM scan_hosts h
        CROSS JOIN (VALUES (%s::text,%s::text,%s::text)) p(source_key,page_key,url)
        WHERE h.host=%s
    """, (source_key, page_key, url, host)).fetchone()[0])


def revoke_route_clearance(conn, claim):
    conn.execute("""
        UPDATE portal_route_revalidations SET state='revoked'
        WHERE host=%s AND source_key=%s AND page_key=%s AND url=%s AND state='validated'
    """, (claim.host, claim.source_key, claim.page_key, claim.url))


# Both worker implementations acquire the host row before touching a hold. Use the
# same conflict semantics for the psycopg scanner and SQLAlchemy verification jobs.
UPSERT_HOLD = """
    ON CONFLICT (host,source_key,page_key,url,method) DO UPDATE SET
        block_code=excluded.block_code,last_seen_at=clock_timestamp(),
        cooldown_until=greatest(portal_listing_holds.cooldown_until,excluded.cooldown_until),
        cleared_at=NULL
"""


def record_listing_hold(conn, claim, code, retry_after=None):
    """Called only after a successful fenced update of scan_hosts in this transaction."""
    conn.execute("""
        INSERT INTO portal_listing_holds(host,source_key,page_key,url,method,block_code,cooldown_until)
        VALUES (%s,%s,%s,%s,scan_listing_method(%s,%s),%s,clock_timestamp()+%s*interval '1 second')
    """ + UPSERT_HOLD, (claim.host, claim.source_key, claim.page_key, claim.url,
                        claim.source_key, claim.page_key, code, max(1800, retry_after or 0)))


def operation_hold_keys(source_key, page_key, method):
    if source_key == "hll" and method == "GET" and page_key.startswith(HLL_REGISTER_KEY_PREFIX):
        return page_key, LEGACY_HLL_HOLD_PAGE_KEY
    return (page_key,)


def operation_hold_key_sql(hold_alias, page_key):
    """Match a hold key after matching the host, source, URL and method."""
    return f"""({hold_alias}.page_key={page_key} OR (
        {hold_alias}.source_key='hll' AND {hold_alias}.method='GET'
        AND starts_with({page_key},'{HLL_REGISTER_KEY_PREFIX}')
        AND {hold_alias}.page_key='{LEGACY_HLL_HOLD_PAGE_KEY}'))"""


def blocked_resource_sql(host="a.host", url="a.url", method="'GET'", page_key=None, source_key=None):
    """Match an exact active operation, including older HLL register holds for the same GET."""
    key_filter = (operation_hold_key_sql("resource", page_key) if page_key else
                  "(resource.page_key='attachment' OR starts_with(resource.page_key,'verification:'))")
    source_filter = f"AND resource.source_key={source_key}" if source_key else ""
    return f"""(SELECT resource.block_code FROM portal_listing_holds resource
        WHERE resource.host={host} AND resource.url={url} AND resource.method={method}
          AND resource.cleared_at IS NULL AND resource.cooldown_until>clock_timestamp()
          AND {key_filter} {source_filter}
        ORDER BY resource.last_seen_at DESC,resource.page_key LIMIT 1)"""


def record_resource_hold(conn, *, host, source_key, page_key, url, token, code, method="GET", retry_after=None):
    """Record a resource refusal only while this worker still owns the HTTP lease."""
    hll_register = len(operation_hold_keys(source_key, page_key, method)) == 2
    # The exact regional PageSpec is shared with the scanner, rather than
    # inventing a verification-only hold identity for the same official GET.
    from critical_app.auto_verify_sources import institution_listing_kind, institution_listing_page

    regional_kind = institution_listing_kind(source_key, url) if method == "GET" else None
    regional_page = institution_listing_page(regional_kind, url)
    regional_listing = bool(regional_page and regional_page.key == page_key)
    if (code not in ROUTE_HOLDS or method not in {"GET", "POST"}
            or not (page_key == "attachment" or page_key.startswith("verification:") or hll_register or regional_listing)):
        raise ValueError("Unrecognized official resource restriction.")
    return conn.execute(text("""
        INSERT INTO portal_listing_holds(host,source_key,page_key,url,method,block_code,cooldown_until)
        SELECT host,:source_key,:page_key,:url,:method,:code,clock_timestamp()+:delay*interval '1 second'
        FROM scan_hosts WHERE host=:host AND lease_token=:token AND lease_until>clock_timestamp()
        FOR UPDATE
    """ + UPSERT_HOLD), {"host": host, "source_key": source_key, "page_key": page_key, "url": url,
                        "method": method, "token": token, "code": code, "delay": max(1800, retry_after or 0)}).rowcount == 1
