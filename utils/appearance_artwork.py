"""Shared representative artwork for decorated weapons, War Paints and Australiums."""
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from .wear_metadata import WEAR_LABELS

TOKEN = re.compile(r"[A-Za-z0-9_-]{10,2048}\Z")
COOLDOWN = 900


def _retry_after(response):
    value = response.headers.get("Retry-After", "")
    try:
        return max(COOLDOWN, int(value))
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(COOLDOWN, int((when - datetime.now(timezone.utc)).total_seconds()))
        except (ValueError, TypeError, OverflowError):
            return COOLDOWN


CACHE_PATH = Path("cache/appearance_artwork.sqlite3")
CATALOG = "https://tastyrock.com/api/public/catalog"
PRICE = "https://sku.pricedb.io/api/sku/"
SCRAP = "https://scrap.tf/img/items/warpaint/"
# TF2Autobot/autobot.tf: src/server/lib/tools/getBaseItemImage.ts uses
# defindex_paintkit_wear_festive.png for a textured item's base artwork.
SCRAP_SKU = re.compile(r"([0-9]{1,6});15;(?:australium;)?(festive;)?pk([0-9]{1,6});w([1-5])\Z")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
CDN = "https://community.cloudflare.steamstatic.com/economy/image/"
TTL = 90 * 86400
MISS_TTL = 3600
INTERVAL = 2
LIMIT = 30
PRICE_INTERVAL = 1
PRICE_LIMIT = 60
STEAM_HOSTS = {"community.cloudflare.steamstatic.com", "community.steamstatic.com",
               "steamcommunity-a.akamaihd.net", "cdn.cloudflare.steamstatic.com",
               "media.steampowered.com", "steamcdn-a.akamaihd.net"}


def appearance(item):
    """Return identity only for the three variant categories, never stock items."""
    try:
        defindex = int(item["defindex"])
    except (KeyError, ValueError, TypeError, OverflowError):
        return None
    if not 0 < defindex < 1000000:
        return None
    aussie = item.get("is_australium") is True
    festive = item.get("is_festivized") is True
    tool = item.get("is_war_paint_tool") is True
    kit, wear = item.get("paintkit_id"), item.get("wear_id")
    decorated = type(kit) is int and 0 <= kit < 1000000 and type(wear) is int and wear in WEAR_LABELS
    if not (aussie or decorated):
        return None
    if (tool or kit is not None or item.get("is_skin")) and not decorated:
        return None
    sku = [str(defindex), "15" if decorated else "11"]
    if aussie:
        sku.append("australium")
    if festive:
        sku.append("festive")
    if decorated:
        sku.extend([f"pk{kit}", f"w{wear}"])
        base = (str(item.get("paintkit_name") or "") + " War Paint" if tool else
                str(item.get("composite_name") or item.get("resolved_name") or ""))
        if not base.strip() or base == " War Paint" or "Unknown" in base:
            base = ""
    else:
        base = re.sub(r"^The ", "", str(item.get("base_name") or ""), flags=re.I)
        if base:
            base = "Australium " + base
    if festive and base:
        base = "Festivized " + base
    if decorated and base:
        base += f" ({WEAR_LABELS[wear]})"
    names = []
    if base and len(base) <= 180:
        names = ["Strange " + base, base] if aussie else [base, "Strange " + base]
    return {"sku": ";".join(sku), "names": names}


def _db():
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(CACHE_PATH, timeout=5)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS appearances (
        sku TEXT PRIMARY KEY, url TEXT, source TEXT, updated REAL
    );
    CREATE TABLE IF NOT EXISTS catalog_names (
        name TEXT PRIMARY KEY, url TEXT, updated REAL
    );
    CREATE TABLE IF NOT EXISTS catalog_searches (
        query TEXT PRIMARY KEY, updated REAL
    );
    CREATE TABLE IF NOT EXISTS provider_budget (
        source TEXT PRIMARY KEY, next_at REAL, window_at REAL, used INTEGER, blocked REAL
    );
    """)
    return db


def _reserve(db, source, now):
    db.execute("BEGIN IMMEDIATE")
    db.execute("INSERT OR IGNORE INTO provider_budget VALUES (?,0,0,0,0)", (source,))
    next_at, window, used, blocked = db.execute(
        "SELECT next_at, window_at, used, blocked FROM provider_budget WHERE source=?", (source,)
    ).fetchone()
    if now - window >= 60:
        window, used = now, 0
    interval, limit = (PRICE_INTERVAL, PRICE_LIMIT) if source == "pricedb" else (INTERVAL, LIMIT)
    if max(next_at, blocked) > now or used >= limit:
        db.commit()
        return False
    db.execute("UPDATE provider_budget SET next_at=?, window_at=?, used=? WHERE source=?",
               (now + interval, window, used + 1, source))
    db.commit()
    return True


def _short_retry(db):
    """Only retry brief local pacing delays, never a provider cooldown."""
    now = time.time()
    delays = []
    for source, next_at, window, used, blocked in db.execute(
        "SELECT source, next_at, window_at, used, blocked FROM provider_budget"
    ):
        limit = PRICE_LIMIT if source == "pricedb" else LIMIT
        if blocked > now or (used >= limit and window + 60 > now):
            continue
        delay = next_at - now
        if 0 < delay <= 2.1:
            delays.append(delay)
    return round(min(delays) + 0.05, 3) if delays else None


def _block(db, source, response):
    with db:
        db.execute("UPDATE provider_budget SET blocked=MAX(blocked,?) WHERE source=?",
                   (time.time() + _retry_after(response), source))


def safe_url(url):
    try:
        p = urlsplit(url)
        if p.scheme != "https" or p.query or p.fragment:
            return False
        if p.netloc in STEAM_HOSTS:
            return (p.path.startswith("/economy/image/") and
                    bool(TOKEN.fullmatch(p.path.removeprefix("/economy/image/"))))
        return p.netloc in ("scrap.tf", "www.scrap.tf") and p.path.startswith("/img/items/warpaint/") and p.path.endswith(".png")
    except (TypeError, ValueError):
        return False


def _catalog_cached(db, names, now):
    for name in names:
        row = db.execute("SELECT url FROM catalog_names WHERE name=? AND updated>=?",
                         (name, now - TTL)).fetchone()
        if row and safe_url(row[0]):
            return row[0]
    return None


def _catalog(db, names):
    if not names:
        return None, "miss"
    now = time.time()
    cached = _catalog_cached(db, names, now)
    if cached:
        return cached, "tastyrock"
    # A single weapon/paint search covers all five exteriors, not just one.
    query = names[0].removeprefix("Strange ")
    for wear in WEAR_LABELS.values():
        query = query.removesuffix(f" ({wear})")
    if len(query) > 100:
        return None, "miss"
    if db.execute("SELECT 1 FROM catalog_searches WHERE query=? AND updated>=?",
                  (query.casefold(), now - MISS_TTL)).fetchone():
        return None, "miss"
    if not _reserve(db, "tastyrock", now):
        return None, "deferred"
    try:
        r = httpx.get(CATALOG, params={"appid": 440, "q": query, "limit": 100},
                      timeout=5, follow_redirects=False)
        if r.status_code in (420, 429):
            _block(db, "tastyrock", r)
            return None, "deferred"
        if r.status_code != 200:
            return None, "deferred"
        rows = r.json().get("items", [])
        by_name = {row.get("market_hash_name"): row.get("icon") for row in rows
                   if isinstance(row, dict) and str(row.get("appid")) == "440"}
        # Save only exact market names with valid image keys, then match
        # requested appearances by exact name including wear.
        entries = [(name, CDN + token, now) for name, token in by_name.items()
                   if isinstance(name, str) and isinstance(token, str) and TOKEN.fullmatch(token)]
        with db:
            db.executemany("INSERT OR REPLACE INTO catalog_names VALUES (?,?,?)", entries)
            db.execute("INSERT OR REPLACE INTO catalog_searches VALUES (?,?)", (query.casefold(), now))
        url = _catalog_cached(db, names, now)
        return (url, "tastyrock") if url else (None, "miss")
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        return None, "deferred"


def _scrap(db, sku):
    """Probe the source-backed direct Scrap.tf variant URL, once per cache miss.

    Do not use the AutoBot composite image endpoint: it is for Unusual
    overlays, which our own cards already render. No redirects are followed.
    """
    match = SCRAP_SKU.fullmatch(sku)
    if not match or ";australium;" in sku:
        return None, "miss"
    defindex, festive, kit, wear = match.groups()
    url = SCRAP + f"{defindex}_{kit}_{wear}_{int(bool(festive))}.png"
    if not _reserve(db, "scrap.tf", time.time()):
        return None, "deferred"
    try:
        with httpx.stream("GET", url, timeout=5, follow_redirects=False) as r:
            if r.status_code in (403, 420, 429):
                _block(db, "scrap.tf", r)
                return None, "deferred"
            if r.status_code == 404:
                return None, "miss"
            if r.status_code != 200:
                return None, "deferred"
            if r.headers.get("content-type", "").split(";")[0].strip().lower() != "image/png":
                return None, "miss"
            prefix = b""
            for chunk in r.iter_bytes():
                prefix += chunk[:8 - len(prefix)]
                if len(prefix) >= 8:
                    break
            if prefix != PNG_MAGIC:
                return None, "miss"
            return url, "scrap.tf"
    except (httpx.HTTPError, ValueError):
        return None, "deferred"


def _pricedb(db, sku):
    if not _reserve(db, "pricedb", time.time()):
        return None, "deferred"
    try:
        with httpx.stream("GET", PRICE + quote(sku, safe=";") + "/image",
                          timeout=5, follow_redirects=False) as r:
            if r.status_code in (420, 429):
                _block(db, "pricedb", r)
                return None, "deferred"
            if r.status_code == 302:
                url = r.headers.get("location", "")
                if safe_url(url):
                    return url, "pricedb"
                return None, "miss"
            return None, "miss" if r.status_code == 404 else "deferred"
    except (httpx.HTTPError, ValueError):
        return None, "deferred"


def lookup(items, *, resolve=True):
    """Return cached artwork immediately; optionally do one paced resolution round."""
    resolved, pending, fallback = {}, {}, {}
    now = time.time()
    with closing(_db()) as db:
        def save(sku, url, source):
            if not url or url == fallback.get(sku) or not safe_url(url):
                return False
            with db:
                db.execute("INSERT OR REPLACE INTO appearances VALUES (?,?,?,?)",
                           (sku, url, source, now))
            resolved[sku] = {"url": url, "source": source}
            pending.pop(sku, None)
            return True

        for item in items:
            identity = appearance(item)
            if identity is None:
                continue
            sku = identity["sku"]
            if sku in resolved or sku in pending:
                continue
            fallback[sku] = item.get("image_url")
            row = db.execute("SELECT url, source, updated FROM appearances WHERE sku=?", (sku,)).fetchone()
            if row and row[0] and now - row[2] < TTL and safe_url(row[0]) and row[0] != fallback[sku]:
                resolved[sku] = {"url": row[0], "source": row[1]}
            elif save(sku, _catalog_cached(db, identity["names"], now), "tastyrock"):
                continue
            elif not row or row[0] or now - row[2] >= MISS_TTL:
                pending[sku] = identity
        if resolve and pending:
            sku, identity = next(iter(pending.items()))
            # Direct Scrap.tf first for textures, then documented PriceDB
            # redirect (also covers Australiums), then the catalog fallback.
            # Every provider has its own persisted pacing/cooldown budget.
            statuses = []
            url, source = _scrap(db, sku)
            statuses.append(source if not url or url != fallback.get(sku) else "miss")
            if not save(sku, url, source):
                url, source = _pricedb(db, sku)
                statuses.append(source if not url or url != fallback.get(sku) else "miss")
                if not save(sku, url, source):
                    url, source = _catalog(db, identity["names"])
                    statuses.append(source if not url or url != fallback.get(sku) else "miss")
                    save(sku, url, source)
                    # A catalog search can populate every wear of a finish.
                    for key, other in list(pending.items()):
                        save(key, _catalog_cached(db, other["names"], now), "tastyrock")
            if sku in pending:
                if all(status == "miss" for status in statuses):
                    with db:
                        db.execute("INSERT OR REPLACE INTO appearances VALUES (?,?,?,?)",
                                   (sku, "", "miss", now))
                    pending.pop(sku, None)
                elif not any(status not in ("miss", "deferred") for status in statuses):
                    retry = _short_retry(db)
                    return {"images": resolved, "status": "paced" if retry else "deferred",
                            "remaining": len(pending), "pending": list(pending),
                            **({"retry_after": retry} if retry else {})}
    return {"images": resolved, "status": "more" if pending else "complete",
            "remaining": len(pending), "pending": list(pending)}
