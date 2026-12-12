from typing import Any, Dict, Tuple, List
import logging
import math
import struct
from .. import local_data
from ..constants import SPELL_MAP
from ..strange_metadata import PART_NAMES, BASE_SCORE_NAMES
from .extract_attr_classes import (
    refresh_attr_classes,
    get_attr_class,
    CRATE_SERIES_CLASSES,
)

logger = logging.getLogger(__name__)

# Compatibility export; actual names are resolved against the current local cache.
_PARTS_BY_ID = PART_NAMES


def _extract_crate_series(asset: Dict[str, Any]) -> str | None:
    """Return crate series name if present."""

    refresh_attr_classes()
    for attr in asset.get("attributes", []):
        idx = attr.get("defindex")
        attr_class = get_attr_class(idx)
        if attr_class in CRATE_SERIES_CLASSES:
            val = int(attr.get("float_value", 0))
            return local_data.CRATE_SERIES_NAMES.get(str(val))
        elif idx == 187:
            logger.warning("Using numeric fallback for crate series index %s", idx)
            val = int(attr.get("float_value", 0))
            return local_data.CRATE_SERIES_NAMES.get(str(val))
    return None


def _extract_australium(asset: Dict[str, Any]) -> bool:
    """Return True if the asset has an Australium attribute."""

    for attr in asset.get("attributes", []):
        idx = attr.get("defindex")
        try:
            if int(idx) == 2027:
                return True
        except (TypeError, ValueError):
            continue
    return False


def _spell_icon(name: str) -> str:
    """Return an emoji icon for the given spell name."""

    lname = name.lower()
    if "foot" in lname:
        return "👣"
    if any(
        word in lname
        for word in (
            "paint",
            "pigment",
            "spectrum",
            "staining",
            "corruption",
            "chromatic",
            "die job",
            "color",
            "dye",
        )
    ):
        return "🖌"
    if "voices from below" in lname:
        return "🗣️"
    if any(
        word in lname
        for word in (
            "croon",
            "bark",
            "snarl",
            "growl",
            "moan",
            "bellow",
            "drawl",
            "bass",
        )
    ):
        return "🎤"
    if "pumpkin" in lname or "gourd" in lname or "squash" in lname:
        return "🎃"
    if "exorcism" in lname or "ghost" in lname:
        return "👻"
    if "fire" in lname:
        return "🔥"
    return "✨"


def _extract_spells(asset: Dict[str, Any]) -> tuple[list[dict], list[str]]:
    """Return badge dictionaries and spell names extracted from attributes."""

    badges: list[dict] = []
    names: list[str] = []

    for attr in asset.get("attributes", []):
        idx_raw = attr.get("defindex")
        try:
            idx = int(idx_raw)
        except (TypeError, ValueError):
            logger.warning("Invalid spell defindex: %r", idx_raw)
            continue

        mapping = SPELL_MAP.get(idx)
        if not mapping:
            continue

        raw = attr.get("float_value") if "float_value" in attr else attr.get("value")
        try:
            val = int(float(raw)) if raw is not None else None
        except (TypeError, ValueError):
            val = None
        if val is None or val not in mapping:
            continue

        name = mapping[val]
        # Use the actual spell attribute category, including Headless Horseshoes.
        # Preserve the legacy emoji identity for existing cached inventories.
        icon = {1004: "🖌", 1005: "👣", 1006: "🗣️", 1007: "🎃",
                1008: "🔥", 1009: "👻"}.get(idx) or _spell_icon(name)
        badges.append(
            {
                "icon": icon,
                "title": name,
                "color": "#A156D6",
                "label": name,
                "type": "spell",
            }
        )
        names.append(name)

    return badges, names


# Intrinsic counters and user-applied parts occupy different slots.
_COUNT_SLOTS = {214: 1, 294: 2, 494: 3, 379: 4, 381: 5, 383: 6}
_TYPE_SLOTS = {292: 1, 293: 2, 495: 3, 380: 4, 382: 5, 384: 6}


def _unsigned_integer(raw):
    if isinstance(raw, bool):
        return None
    try:
        value = float(raw)
        if math.isfinite(value) and value.is_integer() and 0 <= value <= 0xFFFFFFFF:
            return int(value)
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _score_type_value(attr):
    # Score types are commonly returned as float_value, with the raw
    # value carrying IEEE-754 bits in some Steam responses.
    number = _unsigned_integer(attr.get("float_value"))
    if number is not None and number <= 65535:
        return number
    raw = _unsigned_integer(attr.get("value"))
    if raw is None:
        return None
    if raw <= 65535:
        return raw
    decoded = _unsigned_integer(struct.unpack("<f", struct.pack("<I", raw))[0])
    return decoded if decoded is not None and 0 < decoded <= 65535 else None


def _extract_kill_eater_info(
    asset: Dict[str, Any],
) -> Tuple[Dict[int, int], Dict[int, int]]:
    """Decode only known counter pairs, preserving integer scores and zero."""
    counts: Dict[int, int] = {}
    types: Dict[int, int] = {}
    for attr in asset.get("attributes", []) or []:
        if not isinstance(attr, dict):
            continue
        idx = _unsigned_integer(attr.get("defindex"))
        if idx in _COUNT_SLOTS:
            # Count attributes are stored as integers. Prefer value over
            # float_value, which can be a lossy or reinterpreted float.
            count = _unsigned_integer(attr.get("value"))
            if count is None:
                count = _unsigned_integer(attr.get("float_value"))
            if count is not None:
                counts[_COUNT_SLOTS[idx]] = count
        elif idx in _TYPE_SLOTS:
            score_type = _score_type_value(attr)
            if score_type is not None:
                types[_TYPE_SLOTS[idx]] = score_type
    return counts, types


def _score_type_name(score_type):
    if score_type is None:
        return None
    return (local_data.STRANGE_PART_NAMES.get(str(score_type))
            or PART_NAMES.get(score_type) or BASE_SCORE_NAMES.get(score_type))


def _strange_part_details(counts, types):
    """Only user slots are applied parts; unknown counts are not zero."""
    details = []
    for slot in (4, 5, 6):
        score_type = types.get(slot)
        if score_type is None or score_type == 0:
            continue
        details.append({
            "slot": slot - 3,
            "score_type": score_type,
            "name": _score_type_name(score_type) or f"Unknown part #{score_type}",
            "count": counts.get(slot),
        })
    return details


def _extract_strange_parts(asset: Dict[str, Any]) -> List[str]:
    """Compatibility list of user-applied part names."""
    return [part["name"] for part in _strange_part_details(*_extract_kill_eater_info(asset))]


def _trade_hold_timestamp(asset: dict) -> int | None:
    """Return a trade hold expiry timestamp if present."""

    ts = asset.get("steam_market_tradeable_after") or asset.get(
        "steam_market_marketable_after"
    )
    try:
        if ts is not None:
            return int(ts)
    except (TypeError, ValueError):
        pass

    for desc in asset.get("descriptions", []):
        if not isinstance(desc, dict):
            continue
        app_data = desc.get("app_data")
        if not isinstance(app_data, dict):
            continue
        ts = app_data.get("steam_market_tradeable_after") or app_data.get(
            "steam_market_marketable_after"
        )
        try:
            if ts is not None:
                return int(ts)
        except (TypeError, ValueError):
            continue
    return None


def _has_trade_hold(asset: dict) -> bool:
    """Return ``True`` if the item has a temporary trade hold."""

    return _trade_hold_timestamp(asset) is not None


__all__ = [
    "_PARTS_BY_ID",
    "_extract_crate_series",
    "_extract_australium",
    "_extract_spells",
    "_spell_icon",
    "_extract_strange_parts",
    "_extract_kill_eater_info",
    "_trade_hold_timestamp",
    "_has_trade_hold",
]
