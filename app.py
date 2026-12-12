import os
import re
import asyncio
import time
import json
import argparse
import sys
from contextvars import ContextVar
from pathlib import Path
from typing import List, Dict, Any
from types import SimpleNamespace

from dotenv import load_dotenv
from flask import Flask, Response, render_template, request, flash, jsonify, stream_with_context
from utils.steam_api_client import extract_steam_ids
import utils.inventory_processor as ip

from utils import steam_api_client as sac
from utils import local_data
from utils import constants as consts
from utils.price_loader import ensure_prices_cached, ensure_currencies_cached
from utils.cache_manager import _do_refresh, fetch_missing_cache_files

COLOR_YELLOW = "\033[33m"
COLOR_RESET = "\033[0m"

load_dotenv()
if not os.getenv("STEAM_API_KEY"):
    raise ValueError(
        "Required env var missing: STEAM_API_KEY. Make sure you have a .env file or export it."
    )

parser = argparse.ArgumentParser(add_help=False)
parser.add_argument("--refresh", action="store_true")
parser.add_argument("--verbose", action="store_true")
parser.add_argument("--test", action="store_true")
ARGS, _ = parser.parse_known_args()


if ARGS.refresh:
    try:
        loop = asyncio.get_running_loop()
        loop.run_until_complete(_do_refresh())
    except RuntimeError:
        asyncio.run(_do_refresh())
    raise SystemExit(0)


TEST_MODE = ARGS.test
TEST_STEAMID: str = ""
TEST_INVENTORY_RAW: Dict[str, Any] | None = None
TEST_INVENTORY_STATUS: str = ""
TEST_API_RESULTS_DIR: Path | None = None

STEAM_API_KEY = os.environ["STEAM_API_KEY"]

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY") or os.urandom(32)
BADGE_ICON_REGISTRY = json.loads((Path(app.static_folder) / "badge_icons.json").read_text(encoding="utf-8"))

MAX_MERGE_MS = 0
_batch_profiles = ContextVar("batch_profiles", default=None)
local_data.load_files(auto_refetch=True, verbose=ARGS.verbose)
_prices_path = ensure_prices_cached(refresh=ARGS.refresh)
if _prices_path.exists() and _prices_path.stat().st_size <= 2:
    print(
        f'{COLOR_YELLOW}⚠ Pricing unavailable (using empty cache). Inventories will show "Price: N/A".{COLOR_RESET}'
    )
_currencies_path = ensure_currencies_cached(refresh=ARGS.refresh)
try:
    with open(_currencies_path) as f:
        local_data.CURRENCIES = json.load(f)["response"]["currencies"]
except Exception:
    local_data.CURRENCIES = {}

# --- Utility functions ------------------------------------------------------

IGNORED_STACK_KEYS = {
    "level",
    "custom_description",
    "custom_name",
    "origin",
    "id",
    "original_id",
    "inventory",
}

# Item names that should never be merged into quantity stacks
UNSTACKABLE_NAMES = {
    "Killstreak Kit",
    "Specialized Killstreak Kit",
    "Professional Killstreak Kit",
    "Killstreak Kit Fabricator",
}


def stack_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return ``items`` grouped into quantity stacks.

    Items whose ``name`` or ``item_type_name`` appears in
    :data:`UNSTACKABLE_NAMES` are kept separate.  All other items are merged by
    comparing every field except those in :data:`IGNORED_STACK_KEYS`.
    """

    grouped: Dict[str, Dict[str, Any]] = {}
    uniques: List[Dict[str, Any]] = []

    for itm in items:
        if not isinstance(itm, dict):
            continue

        item_name = itm.get("name")
        item_type = itm.get("item_type_name")
        if item_name in UNSTACKABLE_NAMES or item_type in UNSTACKABLE_NAMES:
            new_item = itm.copy()
            new_item.setdefault("quantity", 1)
            uniques.append(new_item)
            continue

        key_obj = {k: v for k, v in itm.items() if k not in IGNORED_STACK_KEYS}
        try:
            key = json.dumps(key_obj, sort_keys=True)
        except TypeError:
            key = str(key_obj)

        if key in grouped:
            grouped[key]["quantity"] += 1
        else:
            new_item = itm.copy()
            new_item.setdefault("quantity", 1)
            grouped[key] = new_item

    return list(grouped.values()) + uniques


async def get_player_summary(steamid64: str) -> Dict[str, Any] | None:
    """Return profile name, avatar URL and TF2 playtime for a user.

    Returns ``None`` if the player summary could not be retrieved.
    """
    print(f"Fetching player summary for {steamid64}")
    players: List[Dict[str, Any]] | None = None
    playtime: float | None = None

    if TEST_MODE and steamid64 == TEST_STEAMID:
        api_dir = Path("cached_inventories") / steamid64 / "api_results"
        summary_file = api_dir / "player_summaries.json"
        playtime_file = api_dir / "playtime.json"

        if summary_file.exists():
            try:
                with summary_file.open() as f:
                    players = json.load(f)
            except Exception:
                players = None
        if playtime_file.exists():
            try:
                with playtime_file.open() as f:
                    playtime = json.load(f)
            except Exception:
                playtime = None

        if players is None or playtime is None:
            players = await sac.get_player_summaries_async([steamid64])
            playtime = await sac.get_tf2_playtime_hours_async(steamid64)
            api_dir.mkdir(parents=True, exist_ok=True)
            with summary_file.open("w") as f:
                json.dump(players, f)
            with playtime_file.open("w") as f:
                json.dump(playtime, f)
    else:
        batch = _batch_profiles.get()
        if batch is None:
            players, playtime = await asyncio.gather(
                sac.get_player_summaries_async([steamid64]),
                sac.get_tf2_playtime_hours_async(steamid64),
            )
        else:
            if batch["task"] is None:
                batch["task"] = asyncio.create_task(
                    sac.get_player_summaries_async(batch["ids"])
                )
            all_players, playtime = await asyncio.gather(
                batch["task"], sac.get_tf2_playtime_hours_async(steamid64)
            )
            players = [p for p in all_players if str(p.get("steamid")) == steamid64]

    if not players:
        return None

    player = players[0]
    profile = player.get(
        "profileurl", f"https://steamcommunity.com/profiles/{steamid64}"
    )
    username = player.get("personaname", steamid64)
    avatar = player.get("avatarfull", "")

    return {
        "username": username,
        "avatar": avatar,
        "playtime": round(playtime, 1),
        "profile": profile,
    }


async def fetch_inventory(steamid64: str) -> Dict[str, Any]:
    """Fetch TF2 inventory items for a user and return items with a status."""
    global TEST_INVENTORY_RAW, TEST_INVENTORY_STATUS

    if TEST_MODE and steamid64 == TEST_STEAMID and TEST_INVENTORY_RAW is not None:
        status = TEST_INVENTORY_STATUS or "parsed"
        data = TEST_INVENTORY_RAW
    else:
        status, data = await sac.fetch_inventory_async(steamid64)
    items: List[Dict[str, Any]] = []
    if status == "parsed":
        try:
            # Local enrichment can be CPU-heavy for a large backpack.
            # Keep the scan event loop free to deliver other ready players.
            valuation = ip.get_valuation_service()
            items = await asyncio.to_thread(
                ip.process_inventory, data, valuation_service=valuation
            )
        except Exception:
            app.logger.exception("Failed to enrich inventory for %s", steamid64)
            status = "failed"
            items = []
    return {"items": items, "status": status}


async def build_user_data_async(steamid64: str) -> Dict[str, Any] | None:
    """Asynchronously build user card data.

    Returns ``None`` if the user summary could not be retrieved.
    """
    t1 = time.perf_counter()
    summary_task = asyncio.create_task(get_player_summary(steamid64))
    inv_task = asyncio.create_task(fetch_inventory(steamid64))
    summary, inv_result = await asyncio.gather(summary_task, inv_task)
    if summary is None:
        summary = {
            "username": steamid64,
            "avatar": "",
            "playtime": None,
            "profile": f"https://steamcommunity.com/profiles/{steamid64}",
        }
        inv_result = {**inv_result, "status": "failed"}
    t2 = time.perf_counter()

    items = inv_result.get("items", [])
    if not isinstance(items, list):
        items = []
    else:
        items = await asyncio.to_thread(stack_items, items)
    status = inv_result.get("status", "failed")

    summary.update({"steamid": steamid64, "items": items, "status": status})

    inventory_fetch_ms = int((t2 - t1) * 1000)
    merge_ms = int((time.perf_counter() - t2) * 1000)
    global MAX_MERGE_MS
    MAX_MERGE_MS = max(MAX_MERGE_MS, merge_ms)
    print(
        f"inventory_fetch_ms={inventory_fetch_ms} merge_ms={merge_ms}",
        flush=True,
    )

    return summary


def normalize_user_payload(user: Dict[str, Any]) -> SimpleNamespace:
    """Return a namespace with ``items`` guaranteed to be a list."""

    items = user.get("items", [])
    user["items"] = items if isinstance(items, list) else []
    return SimpleNamespace(**user)


async def fetch_and_process_single_user(steamid64: int) -> str:
    try:
        user = await build_user_data_async(str(steamid64))
    except Exception:
        app.logger.warning("Retry failed for %s", steamid64)
        user = None
    user = normalize_user_payload(user or failed_user(str(steamid64)))
    return render_template("_user.html", user=user)


def failed_user(steamid64: str) -> Dict[str, Any]:
    """Keep a retryable card when upstream data is unavailable."""
    return {
        "steamid": steamid64,
        "username": steamid64,
        "avatar": "",
        "playtime": None,
        "profile": f"https://steamcommunity.com/profiles/{steamid64}",
        "items": [],
        "status": "failed",
    }


ITEM_STREAM_BATCH = 48


async def progressive_user_card(sid: str, emit):
    """Stream locally enriched batches; finalize with the normal sort/stack."""
    started = time.perf_counter()
    enrich_ms = render_ms = stack_ms = valuation_ms = profile_wait_ms = 0
    summary_task = asyncio.create_task(get_player_summary(sid))
    default = failed_user(sid)
    async def profile():
        try:
            return await summary_task or {}
        except Exception:
            app.logger.warning("Profile unavailable for %s", sid)
            return {}

    try:
        if TEST_MODE and sid == TEST_STEAMID and TEST_INVENTORY_RAW is not None:
            status, data = TEST_INVENTORY_STATUS or "parsed", TEST_INVENTORY_RAW
        else:
            status, data = await sac.fetch_inventory_async(sid)
        fetch_ms = int((time.perf_counter() - started) * 1000)
        raw = data.get("items", []) if status == "parsed" and isinstance(data, dict) else []
        if not isinstance(raw, list):
            raw = []
        items = []
        if raw:
            initial_profile = await profile() if summary_task.done() else {}
            preview = {**default, **initial_profile, "status": "processing", "items": []}
            await emit({"type": "preview", "steamid": sid,
                        "html": render_template("_user.html", user=normalize_user_payload(preview)),
                        "total": len(raw)})
            t = time.perf_counter()
            valuation = await asyncio.to_thread(ip.get_valuation_service)
            valuation_ms = int((time.perf_counter() - t) * 1000)
            for start in range(0, len(raw), ITEM_STREAM_BATCH):
                batch = raw[start:start + ITEM_STREAM_BATCH]
                t = time.perf_counter()
                enriched = await asyncio.to_thread(
                    ip.enrich_inventory, {"items": batch}, valuation_service=valuation
                )
                enrich_ms += int((time.perf_counter() - t) * 1000)
                items.extend(enriched)
                t = time.perf_counter()
                html = render_template("_inventory_items.html", items=enriched)
                render_ms += int((time.perf_counter() - t) * 1000)
                await emit({"type": "items", "steamid": sid,
                            "html": html,
                            "processed": min(start + len(batch), len(raw)), "total": len(raw)})
                await asyncio.sleep(0)
            t = time.perf_counter()
            items = await asyncio.to_thread(lambda: stack_items(ip.sort_inventory(items)))
            stack_ms = int((time.perf_counter() - t) * 1000)
        # A slow or missing playtime response must not discard an inventory
        # that was already fetched successfully. Preview items remain visible
        # while the profile completes.
        t = time.perf_counter()
        metadata = await profile()
        profile_wait_ms = int((time.perf_counter() - t) * 1000)
        user = {**default, **metadata, "steamid": sid, "items": items, "status": status}
        print(
            f"scan_timing raw_items={len(raw)} stacks={len(items)} status={status} "
            f"steam_inventory_ms={fetch_ms} valuation_ms={valuation_ms} "
            f"enrich_ms={enrich_ms} preview_html_ms={render_ms} stack_ms={stack_ms} "
            f"profile_wait_ms={profile_wait_ms} total_ms={int((time.perf_counter()-started)*1000)}",
            flush=True,
        )
        return user
    finally:
        if not summary_task.done():
            summary_task.cancel()
            await asyncio.gather(summary_task, return_exceptions=True)


async def scan_user_cards(ids: List[str], emit, *, progressive=False) -> None:
    """Render and deliver each player as soon as their scan finishes."""
    unique_ids = list(dict.fromkeys(str(s) for s in ids))
    limit = asyncio.Semaphore(6)

    async def scan_one(sid):
        async with limit:
            try:
                user = await progressive_user_card(sid, emit) if progressive else await build_user_data_async(sid)
            except Exception:
                app.logger.warning("Scan failed for %s", sid)
                user = None
            if not isinstance(user, dict) or not (
                user.get("username") or user.get("personaname")
            ):
                user = failed_user(sid)
            user_ns = normalize_user_payload(user)
            t = time.perf_counter()
            html = render_template("_user.html", user=user_ns)
            if progressive:
                print(f"scan_final_html items={len(user_ns.items)} ms={int((time.perf_counter()-t)*1000)} bytes={len(html.encode('utf-8'))}", flush=True)
            return {
                "type": "card",
                "steamid": sid,
                "status": user_ns.status,
                "html": html,
            }

    async with sac.scan_http_client():
        batch = None if TEST_MODE else {"ids": unique_ids, "task": None}
        token = _batch_profiles.set(batch)
        tasks = [asyncio.create_task(scan_one(sid)) for sid in unique_ids]
        try:
            for task in asyncio.as_completed(tasks):
                await emit(await task)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if batch and batch["task"] is not None:
                if not batch["task"].done():
                    batch["task"].cancel()
                await asyncio.gather(batch["task"], return_exceptions=True)
            _batch_profiles.reset(token)


async def fetch_and_process_many(
    ids: List[str],
) -> tuple[List[str], List[str], List[str]]:
    """Keep the original JSON endpoint and its input-ordered result lists."""
    cards = {}

    async def collect(card):
        cards[card["steamid"]] = card

    await scan_user_cards(ids, collect)
    completed, failed, failed_ids = [], [], []
    for sid in dict.fromkeys(str(s) for s in ids):
        card = cards[sid]
        if card["status"] == "failed":
            failed.append(card["html"])
            failed_ids.append(sid)
        else:
            completed.append(card["html"])
    return completed, failed, failed_ids


def stream_scan(ids: List[str], invalid: int, *, progressive=False):
    """Bridge the async scan to Flask's WSGI streaming response.

    The producer runs on one event loop for the lifetime of the response;
    closing the iterator cancels unfinished work and closes HTTP connections.
    """
    def line(event):
        return json.dumps(event, ensure_ascii=False) + "\n"

    yield line({"type": "start", "total": len(ids), "invalid": invalid})
    loop = asyncio.new_event_loop()
    queue = asyncio.Queue(maxsize=1)

    async def produce():
        try:
            await scan_user_cards(ids, queue.put, progressive=progressive)
        except Exception:
            app.logger.exception("Streaming scan failed")
            await queue.put({"type": "error", "message": "Scan interrupted"})
        else:
            await queue.put({"type": "done"})

    producer = loop.create_task(produce())
    try:
        while True:
            event = loop.run_until_complete(queue.get())
            yield line(event)
            if event["type"] in ("done", "error"):
                break
    finally:
        if not producer.done():
            producer.cancel()
        loop.run_until_complete(asyncio.gather(producer, return_exceptions=True))
        pending = asyncio.all_tasks(loop)
        for task in pending:
            task.cancel()
        if pending:
            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
        loop.close()


async def _setup_test_mode() -> None:
    """Initialize test mode and preload inventory data."""

    global TEST_STEAMID, TEST_INVENTORY_RAW, TEST_INVENTORY_STATUS

    cache_dir = Path("cached_inventories")
    cache_dir.mkdir(exist_ok=True)
    last_file = cache_dir / "last.txt"

    steamid: str | None = None
    if last_file.exists():
        last = last_file.read_text().strip()
        ans = input(f"Reuse last test inventory ({last})? (y/n): ").strip().lower()
        if ans.startswith("y"):
            steamid = last

    if not steamid:
        steamid = input("Enter SteamID64 for test inventory: ").strip()

    last_file.write_text(steamid)

    cache_file = cache_dir / f"{steamid}.json"
    api_dir = cache_dir / steamid / "api_results"
    api_dir.mkdir(parents=True, exist_ok=True)
    global TEST_API_RESULTS_DIR
    TEST_API_RESULTS_DIR = api_dir
    inv_api_file = api_dir / "inventory.json"
    summary_file = api_dir / "player_summaries.json"
    playtime_file = api_dir / "playtime.json"

    while True:
        if cache_file.exists():
            ans = (
                input(
                    f"Cached inventory found for {steamid}. Use cached version? (y/n): "
                )
                .strip()
                .lower()
            )
            if ans.startswith("y"):
                with cache_file.open() as f:
                    TEST_INVENTORY_RAW = json.load(f)
                TEST_INVENTORY_STATUS = "parsed"
                print("Loaded cached inventory for testing.")
                break
        status, data = await sac.fetch_inventory_async(steamid)
        if status != "failed":
            TEST_INVENTORY_RAW = data
            TEST_INVENTORY_STATUS = status
            with cache_file.open("w") as f:
                json.dump(data, f)
            break
        print(
            "Failed to fetch inventory. Steam may be down or unreachable. Try again later."
        )
        if input("Retry? (y/n): ").strip().lower() != "y":
            raise SystemExit(1)

    # save inventory API result
    with inv_api_file.open("w") as f:
        json.dump(TEST_INVENTORY_RAW, f)

    if summary_file.exists():
        with summary_file.open() as f:
            summary_data = json.load(f)
    else:
        summary_data = await sac.get_player_summaries_async([steamid])
        with summary_file.open("w") as f:
            json.dump(summary_data, f)

    if playtime_file.exists():
        with playtime_file.open() as f:
            playtime_data = json.load(f)
    else:
        playtime_data = await sac.get_tf2_playtime_hours_async(steamid)
        with playtime_file.open("w") as f:
            json.dump(playtime_data, f)

    TEST_STEAMID = steamid
    user = normalize_user_payload(await build_user_data_async(steamid))
    app.config["PRELOADED_USERS"] = [user]
    app.config["TEST_STEAMID"] = steamid


@app.post("/retry/<int:steamid64>")
async def retry_single(steamid64: int):
    """Reprocess a single user and return a rendered snippet."""
    return await fetch_and_process_single_user(steamid64)


@app.post("/api/users")
async def api_users():
    """Return rendered user cards for multiple Steam IDs."""

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Expected a JSON object"}), 400
    ids_raw = payload.get("ids", [])
    if not isinstance(ids_raw, list):
        return jsonify({"error": "ids must be a list"}), 400
    if len(ids_raw) > 100:
        return jsonify({"error": "Maximum 100 IDs per request"}), 400

    ids: List[str] = []
    invalid_count = 0
    for raw in ids_raw:
        try:
            ids.append(await asyncio.to_thread(sac.convert_to_steam64, str(raw)))
        except ValueError:
            invalid_count += 1
    if not ids:
        return jsonify({"error": "Invalid Steam ID"}), 400

    completed, failed, _ = await fetch_and_process_many(ids)
    return jsonify({"completed": completed, "failed": failed, "invalid": invalid_count})


@app.post("/api/users/stream")
def api_users_stream():
    """Return newline-delimited JSON cards as individual scans complete."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Expected a JSON object"}), 400
    raw = payload.get("ids", [])
    if not isinstance(raw, list) or len(raw) > 100:
        return jsonify({"error": "Expected a list of at most 100 IDs"}), 400
    ids = []
    invalid = 0
    for value in raw:
        try:
            ids.append(sac.convert_to_steam64(str(value)))
        except ValueError:
            invalid += 1
    ids = list(dict.fromkeys(ids))
    if not ids:
        return jsonify({"error": "Invalid Steam ID"}), 400
    return Response(
        stream_with_context(stream_scan(ids, invalid, progressive=payload.get("progressive") is True)),
        mimetype="application/x-ndjson",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


def variant_image_mode():
    mode = os.getenv("TF2_VARIANT_IMAGES", "live").lower()
    return mode if mode in ("off", "cache", "live") else "off"


@app.context_processor
def variant_image_preferences():
    try:
        key_ref = float(local_data.CURRENCIES["keys"]["price"]["value_raw"])
    except (KeyError, TypeError, ValueError, OverflowError):
        key_ref = 0
    return {"variant_image_mode": variant_image_mode(), "summary_key_ref": key_ref if 0 < key_ref < float("inf") else 0, "badge_icon_registry": BADGE_ICON_REGISTRY}


@app.post("/api/appearance-artwork")
def api_appearance_artwork():
    mode = variant_image_mode()
    if mode == "off":
        return jsonify({"images": {}, "status": "disabled", "pending": []})
    payload = request.get_json(silent=True)
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list) or not 1 <= len(items) <= 500 or any(not isinstance(i, dict) for i in items):
        return jsonify({"error": "Invalid appearance request"}), 400
    resolve = payload.get("resolve", False)
    if type(resolve) is not bool:
        return jsonify({"error": "Invalid resolve option"}), 400
    # Import and perform lookups only in this separate endpoint, never
    # in inventory enrichment, template rendering or stream generation.
    from utils import appearance_artwork
    try:
        if not any(appearance_artwork.appearance(item) for item in items):
            return jsonify({"images": {}, "status": "complete", "remaining": 0})
        started = time.perf_counter()
        result = appearance_artwork.lookup(items, resolve=resolve and mode == "live")
        print(f"artwork_timing requested={len(items)} matched={len(result['images'])} status={result['status']} ms={int((time.perf_counter()-started)*1000)}", flush=True)
        return jsonify(result)
    except Exception:
        app.logger.warning("Variant artwork lookup failed", exc_info=True)
        return jsonify({"images": {}, "status": "unavailable"})


@app.post("/api/cache/refresh")
def api_cache_refresh():
    """Refresh the existing schema and Backpack.tf caches on explicit request."""
    # This local web app has no login. A custom header and JSON request prevent
    # ordinary cross-site form submissions from triggering expensive refreshes.
    origin = request.headers.get("Origin")
    if (request.headers.get("X-TF2-Refresh") != "1" or not request.is_json or
            request.headers.get("Sec-Fetch-Site") == "cross-site" or
            (origin and origin.rstrip("/") != request.host_url.rstrip("/"))):
        return jsonify({"error": "Same-origin settings request required"}), 403
    if request.get_json(silent=True) != {"refresh": True}:
        return jsonify({"error": "Explicit refresh required"}), 400
    from utils import runtime_refresh
    try:
        return jsonify(runtime_refresh.refresh_now())
    except runtime_refresh.RefreshBusy:
        return jsonify({"error": "A data refresh is already running"}), 409
    except runtime_refresh.RefreshCooldown:
        return jsonify({"error": "Please wait a minute between refresh attempts"}), 429
    except Exception as exc:
        # Do not print exception URLs: Backpack.tf request URLs contain keys.
        app.logger.warning("Manual cache refresh failed: %s", type(exc).__name__)
        return jsonify({"error": "Data refresh failed. Previous cache retained if available."}), 502


@app.get("/api/constants")
def api_constants():
    """Return static constant mappings for client usage."""
    return jsonify(
        {
            "paint_colors": consts.PAINT_COLORS,
            "sheen_names": consts.SHEEN_NAMES,
            "killstreak_sheen_colors": consts.KILLSTREAK_SHEEN_COLORS,
            "killstreak_tiers": consts.KILLSTREAK_TIERS,
            "killstreak_effects": consts.KILLSTREAK_EFFECTS,
            "origin_map": consts.ORIGIN_MAP,
        }
    )


# --- Flask routes -----------------------------------------------------------


@app.route("/", methods=["GET", "POST"])
async def index():
    completed_users: List[Dict[str, Any] | str] = []
    failed_users: List[Dict[str, Any] | str] = []
    steamids_input = ""
    ids: List[str] = []
    invalid: List[str] = []
    failed_ids: List[str] = []
    if request.method == "GET" and app.config.get("PRELOADED_USERS"):
        users = app.config.get("PRELOADED_USERS", [])
        steamids_input = app.config.get("TEST_STEAMID", "")
        completed_users = [u for u in users if getattr(u, "status", "") != "failed"]
        failed_users = [u for u in users if getattr(u, "status", "") == "failed"]
        failed_ids = [u.steamid for u in failed_users]
    if request.method == "POST":
        steamids_input = request.form.get("steamids", "")
        tokens = re.split(r"\s+", steamids_input.strip())
        raw_ids = extract_steam_ids(steamids_input)
        invalid = [t for t in tokens if t and t not in raw_ids]
        for token in raw_ids:
            try:
                ids.append(await asyncio.to_thread(sac.convert_to_steam64, token))
            except ValueError:
                invalid.append(token)
        print(f"Parsed {len(ids)} valid IDs, {len(invalid)} tokens ignored")
        if ids:
            if invalid:
                flash(f"Ignored {len(invalid)} invalid input(s).")
            completed_users, failed_users, failed_ids = await fetch_and_process_many(
                ids
            )
        else:
            flash(
                "No valid Steam IDs found. Please input in SteamID64, SteamID2, or SteamID3 format."
            )
            return render_template(
                "index.html",
                completed_users=[],
                failed_users=[],
                steamids=steamids_input,
                ids=[],
                failed_ids=[],
            )
    return render_template(
        "index.html",
        completed_users=completed_users,
        failed_users=failed_users,
        steamids=steamids_input,
        ids=ids,
        failed_ids=failed_ids,
        debug_ms=MAX_MERGE_MS if os.getenv("FLASK_DEBUG") else None,
    )


if __name__ == "__main__":

    async def _main() -> None:
        print(
            "\N{LEFT-POINTING MAGNIFYING GLASS} Validating schema and pricing cache..."
        )
        ok, refreshed, schema_refreshed = await fetch_missing_cache_files()
        if not ok:
            print("\N{CROSS MARK} Could not fetch required schema. Exiting.")
            raise SystemExit(1)
        # Reload schema now that it's guaranteed to exist
        local_data.load_files(auto_refetch=False)
        if schema_refreshed and not TEST_MODE:
            print(
                f"{COLOR_YELLOW}🔄 Restarting to load updated schema...{COLOR_RESET}",
                flush=True,
            )
            os.execv(sys.executable, [sys.executable] + sys.argv)

        port = int(os.getenv("PORT", 5000))
        if TEST_MODE:
            await _setup_test_mode()
        app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)

    asyncio.run(_main())
