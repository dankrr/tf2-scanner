"""Explicit, local-admin cache refresh without restarting the container.

Download into staging first. Do not replace the working caches on an
upstream failure. The publication lock covers local work only.
"""
import asyncio
import math
import os
import shutil
import tempfile
import time
from pathlib import Path
from threading import Lock

import httpx

from . import local_data, price_loader, valuation_service
from .cache_io import write_json_atomic
from .cache_manager import _download_schema_section
from .inventory.extract_attr_classes import refresh_attr_classes
from .inventory.processor import _get_special_attr_defindexes
from .runtime_data import write_runtime_data
from .schema_provider import SchemaProvider

_refresh_lock = Lock()
_last_attempt = None
REFRESH_COOLDOWN = 60


class RefreshBusy(Exception):
    pass


class RefreshCooldown(Exception):
    pass


def _currency_data(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid currency response")
    response = data.get("response")
    if not isinstance(response, dict) or response.get("success", 1) != 1:
        raise ValueError("Invalid currency response")
    currencies = response.get("currencies")
    if not isinstance(currencies, dict):
        raise ValueError("Missing currencies")
    try:
        key = float(currencies["keys"]["price"]["value_raw"])
    except (KeyError, ValueError, TypeError, OverflowError):
        raise ValueError("Missing key conversion") from None
    if not math.isfinite(key) or key <= 0:
        raise ValueError("Invalid key conversion")
    return currencies


async def _download_fresh(stage):
    provider = SchemaProvider(cache_dir=stage / "schema")
    semaphore = asyncio.Semaphore(4)
    key = price_loader._require_key()
    async with httpx.AsyncClient(follow_redirects=False) as client:
        async def schema(section, endpoint):
            async with semaphore:
                await _download_schema_section(client, provider, section, endpoint)

        async def bptf(endpoint, filename, validate):
            async with semaphore:
                response = await client.get(
                    "https://backpack.tf/api/" + endpoint,
                    params={"raw": 1, "key": key},
                    headers={"accept": "application/json"},
                    timeout=25,
                )
                response.raise_for_status()
                data = response.json()
                if not validate(data):
                    raise ValueError("Invalid Backpack.tf response")
                await asyncio.to_thread(write_json_atomic, stage / filename, data)

        tasks = [schema(section, endpoint) for section, endpoint in provider.ENDPOINTS.items()]
        tasks += [
            bptf("IGetPrices/v4", "prices.json", price_loader._usable_prices),
            bptf("IGetCurrencies/v1", "currencies.json", _currency_data),
        ]
        # Wait for every staged download to finish, even on partial failure.
        results = await asyncio.gather(*tasks, return_exceptions=True)
        if any(isinstance(result, BaseException) for result in results):
            raise RuntimeError("One or more upstream data downloads failed")
    prices = price_loader.build_price_map(stage / "prices.json")
    if not prices:
        raise ValueError("Empty derived price map")
    price_loader.dump_price_map(prices, stage / "price_map.json")
    return provider, prices


def _targets(stage, provider):
    configured = {
        "items": local_data.ITEMS_FILE,
        "attributes": local_data.ATTRIBUTES_FILE,
        "particles": local_data.PARTICLES_FILE,
        "qualities": local_data.QUALITIES_FILE,
        "effects": local_data.EFFECT_FILE,
        "paints": local_data.PAINT_FILE,
        "paintkits": local_data.PAINTKIT_FILE,
        "wears": local_data.WEAR_FILE,
        "item_grade_v2": local_data.ITEM_GRADE_FILE,
        "string_lookups": local_data.STRING_LOOKUPS_FILE,
    }
    targets = {}
    for section in provider.ENDPOINTS:
        source = provider._cache_file(section)
        target = configured.get(section, local_data.ATTRIBUTES_FILE.parent / source.name)
        targets[Path(target).resolve()] = source
    targets[price_loader.PRICES_FILE.resolve()] = stage / "prices.json"
    targets[price_loader.PRICE_MAP_FILE.resolve()] = stage / "price_map.json"
    targets[price_loader.CURRENCIES_FILE.resolve()] = stage / "currencies.json"
    targets[local_data.CURRENCIES_FILE.resolve()] = stage / "currencies.json"
    return targets


def _atomic_copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="." + target.name + ".", dir=target.parent)
    os.close(fd)
    temp = Path(name)
    try:
        shutil.copy2(source, temp)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def _publish(stage, targets, prices):
    # All network requests finished before we take the writer lock.
    service = valuation_service.ValuationService(price_map=prices)
    with write_runtime_data():
        previous = {name: value for name, value in vars(local_data).items()
                    if name.isupper() and isinstance(value, dict)}
        previous_service = valuation_service._default_service
        backups = {}
        for index, target in enumerate(targets):
            backup = stage / f"backup-{index}"
            if target.exists():
                shutil.copy2(target, backup)
                backups[target] = backup
            else:
                backups[target] = None
        published = []
        try:
            for target, source in targets.items():
                _atomic_copy(source, target)
                published.append(target)
            # Load the entire schema, then publish the new valuation singleton.
            # Use a fresh currency dictionary rather than mutating the old one.
            local_data.CURRENCIES = {}
            local_data.load_files(auto_refetch=False)
            if not all((local_data.ITEMS_BY_DEFINDEX, local_data.SCHEMA_ATTRIBUTES,
                        local_data.QUALITIES_BY_INDEX, local_data.PARTICLE_NAMES,
                        local_data.CURRENCIES)):
                raise ValueError("Refreshed schema could not be loaded")
            _get_special_attr_defindexes.cache_clear()
            refresh_attr_classes()
            valuation_service._default_service = service
        except Exception:
            for name, value in previous.items():
                setattr(local_data, name, value)
            valuation_service._default_service = previous_service
            _get_special_attr_defindexes.cache_clear()
            refresh_attr_classes()
            for target in reversed(published):
                backup = backups[target]
                if backup is None:
                    target.unlink(missing_ok=True)
                else:
                    _atomic_copy(backup, target)
            raise


def refresh_now():
    """One user-triggered refresh at a time, with a short shared cooldown."""
    global _last_attempt
    if not _refresh_lock.acquire(blocking=False):
        raise RefreshBusy()
    try:
        now = time.monotonic()
        if _last_attempt is not None and now - _last_attempt < REFRESH_COOLDOWN:
            raise RefreshCooldown()
        _last_attempt = now
        with tempfile.TemporaryDirectory(prefix="tf2-data-refresh-") as directory:
            stage = Path(directory)
            provider, prices = asyncio.run(_download_fresh(stage))
            targets = _targets(stage, provider)
            _publish(stage, targets, prices)
        return {"schema_files": len(provider.ENDPOINTS), "price_entries": len(prices),
                "updated_at": int(time.time())}
    finally:
        _refresh_lock.release()
