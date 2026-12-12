from typing import Any, Dict, Tuple
import logging
import math
import re
import struct

from .. import local_data
from ..constants import PAINT_COLORS
from ..helpers import best_match_from_keys
from ..wear_helpers import _decode_seed_info
from ..wear_metadata import WEAR_LABELS, wear_id_from_name
from ..paintkit_metadata import paintkit_key
from .extract_attr_classes import (
    refresh_attr_classes,
    get_attr_class,
    PAINT_CLASSES,
    PAINTKIT_CLASSES,
)

logger = logging.getLogger(__name__)


def _extract_paint(asset: Dict[str, Any]) -> Tuple[str | None, str | None]:
    """Return paint name and hex color if present."""

    refresh_attr_classes()
    for attr in asset.get("attributes", []):
        idx = attr.get("defindex")
        attr_class = get_attr_class(idx)
        if attr_class in PAINT_CLASSES:
            val = int(attr.get("float_value", 0))
            name = local_data.PAINT_NAMES.get(str(val))
            hex_color = PAINT_COLORS.get(val, (None, None))[1]
            if not name:
                name = PAINT_COLORS.get(val, (None, None))[0]
            if hex_color and not re.match(r"^#[0-9A-Fa-f]{6}$", hex_color):
                hex_color = None
            return name, hex_color
        elif idx in (142, 261):
            logger.warning("Using numeric fallback for paint index %s", idx)
            val = int(attr.get("float_value", 0))
            name = local_data.PAINT_NAMES.get(str(val))
            hex_color = PAINT_COLORS.get(val, (None, None))[1]
            if not name:
                name = PAINT_COLORS.get(val, (None, None))[0]
            if hex_color and not re.match(r"^#[0-9A-Fa-f]{6}$", hex_color):
                hex_color = None
            return name, hex_color
    return None, None


def _extract_pattern_seed(asset: Dict[str, Any]) -> int | None:
    """Return pattern seed if present."""

    _, seed = _decode_seed_info(asset.get("attributes", []))
    return seed


def _extract_econ_tag(
    asset: Dict[str, Any], *, category: str, category_name: str | None = None
) -> str | None:
    """Return localized Steam Econ tag value for a category if present."""

    tags = asset.get("tags")
    if not isinstance(tags, list):
        return None
    category = category.lower()
    category_name = category_name.lower() if category_name else None
    for tag in tags:
        if not isinstance(tag, dict):
            continue
        tag_category = str(tag.get("category", "")).lower()
        tag_category_name = str(tag.get("category_name", "")).lower()
        if tag_category != category and (
            category_name is None or tag_category_name != category_name
        ):
            continue
        raw = (
            tag.get("localized_tag_name")
            or tag.get("name")
            or tag.get("internal_name")
        )
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    return None


def _extract_wear_attr_value(
    asset: Dict[str, Any]
) -> tuple[float | None, Any | None, int | None]:
    """Return ``(wear_raw_float, wear_raw, source_attr)`` from canonical TF2 wear data.

    TF2 decorated exterior metadata is canonically stored on attribute defindex ``725``
    (``set_item_texture_wear``). This helper intentionally ignores unrelated numeric
    attributes so gameplay counters or paintkit values cannot be misinterpreted as wear.
    """

    candidates = []
    for attr in asset.get("attributes", []) or []:
        if not isinstance(attr, dict):
            continue
        try:
            idx = int(attr.get("defindex"))
        except (TypeError, ValueError):
            continue
        if idx != 725 and get_attr_class(idx) != "set_item_texture_wear":
            continue
        candidates.append((idx, attr))

    # Actual item attribute 725 wins over aliases, regardless of array order.
    for idx, attr in sorted(candidates, key=lambda pair: pair[0] != 725):
        raw = attr.get("float_value")
        if raw is None:
            raw = attr.get("value")
            # The Steam Web API can carry the IEEE-754 bits in its integer value.
            try:
                bits = int(raw)
                if float(raw) == bits and 0x3E000000 <= bits <= 0x3F800000:
                    return struct.unpack("<f", struct.pack("<I", bits))[0], raw, idx
            except (TypeError, ValueError, OverflowError):
                pass
        try:
            return float(raw), raw, idx
        except (TypeError, ValueError):
            logger.warning("Invalid canonical wear value: %r", raw)
            return None, raw, idx
    return None, None, None


def _wear_name_from_id(wear_id: int) -> str | None:
    """Use the canonical TF2 enum, not arbitrary schema-cache numbering."""
    return WEAR_LABELS.get(wear_id)


def _decode_texture_wear(wear_raw_float: float | None) -> tuple[int | None, str | None]:
    """Decode the five TF2 texture-wear levels, not CS-style wear thresholds."""
    if wear_raw_float is None:
        return None, None
    if not math.isfinite(wear_raw_float) or not 0 <= wear_raw_float <= 1:
        logger.warning("Wear value out of range: %r", wear_raw_float)
        return None, None
    wear_id = round(wear_raw_float * 5)
    if wear_id not in WEAR_LABELS:
        return None, None
    return wear_id, _wear_name_from_id(wear_id)


def resolve_wear(asset: Dict[str, Any]) -> Dict[str, Any]:
    """Resolve one consistent exterior for weapons and War Paint tools."""
    raw_float, raw, source_attr = _extract_wear_attr_value(asset)
    attr_id, mapped_name = _decode_texture_wear(raw_float)
    econ_wear = _extract_econ_tag(asset, category="Exterior", category_name="Exterior")
    tag_id = wear_id_from_name(econ_wear)
    wear_id = tag_id or attr_id
    wear_name = WEAR_LABELS.get(wear_id)
    wear_source = "econ_tag" if tag_id else "schema_wears" if attr_id else "none"
    # Do not pair a tag-derived exterior with a contradictory attribute float.
    wear_float = raw_float if attr_id is not None and attr_id == wear_id else None

    return {
        "wear": wear_name,
        "wear_name": wear_name,
        "exterior": wear_name,
        "wear_float": wear_float,
        "wear_raw": raw,
        "wear_raw_float": raw_float if attr_id is not None else None,
        "wear_id": wear_id,
        "wear_source_attr": source_attr if attr_id is not None else None,
        "wear_source": wear_source,
    }


def _extract_wear(asset: Dict[str, Any]) -> str | None:
    """Backward-compatible wear extractor returning only the wear name."""

    return resolve_wear(asset).get("wear_name")


def _extract_wear_float(asset: Dict[str, Any]) -> float | None:
    """Backward-compatible helper returning normalized wear float when available."""

    return resolve_wear(asset).get("wear_float")


def _slug_to_paintkit_name(slug: str) -> str:
    """Return a human readable paintkit name from schema slug."""

    if slug.endswith("_mk_ii"):
        base = slug[:-6]
        return base.replace("_", " ").title() + " Mk.II"
    return slug.replace("_", " ").title()


LEGACY_SKIN_COLLECTIONS = {
    "concealedkiller", "craftsmann", "powerhouse", "teufort",
    "warbird", "gentlemanne", "harvest", "pyroland",
    "toughbreak", "gunmettle", "invasion",
}


def _legacy_skin_slug(schema_entry):
    name = schema_entry.get("name")
    if isinstance(name, str):
        parts = name.casefold().split("_", 2)
        if len(parts) == 3 and parts[0] in LEGACY_SKIN_COLLECTIONS:
            return parts[2]
    return None


def _legacy_paintkit(schema_entry):
    slug = _legacy_skin_slug(schema_entry)
    if not slug:
        return None, None
    wanted = paintkit_key(slug)
    for name, idx in local_data.PAINTKIT_NAMES.items():
        if paintkit_key(name) == wanted:
            return idx, name
    name = _slug_to_paintkit_name(slug)
    match = best_match_from_keys(name, local_data.PAINTKIT_NAMES.keys())
    if match and paintkit_key(match).endswith("mkii") == wanted.endswith("mkii"):
        return local_data.PAINTKIT_NAMES[match], match
    return None, None


def _paintkit_number(raw):
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value) or not value.is_integer() or not 0 <= value < 2**31:
        return None
    return int(value)


def _extract_paintkit(
    asset: Dict[str, Any], schema_entry: Dict[str, Any]
) -> tuple[int | None, str | None]:
    """Read instance paintkit, then static schema attributes and legacy skin name."""
    legacy_id, legacy_name = _legacy_paintkit(schema_entry)
    for attrs in (asset.get("attributes"), schema_entry.get("attributes")):
        for attr in attrs or []:
            if not isinstance(attr, dict):
                continue
            try:
                idx = int(attr.get("defindex"))
            except (TypeError, ValueError):
                idx = None
            attr_class = get_attr_class(idx)
            attr_name = str(attr.get("name", "")).casefold()
            if idx != 834 and attr_class != "paintkit_proto_def_index" and attr_name != "paintkit_proto_def_index":
                continue
            raw = attr.get("value")
            if raw is None:
                raw = attr.get("float_value")
            number = _paintkit_number(raw)
            if number is None:
                continue
            name = local_data.PAINTKIT_NAMES_BY_ID.get(str(number))
            if name:
                return number, name
            if number == legacy_id:
                return number, legacy_name
            return number, "Unknown"

    # Original Gun Mettle / Tough Break skins can have the paintkit encoded
    # solely in the definition's internal name.
    if legacy_id is not None:
        return legacy_id, legacy_name

    # Compatibility for older payloads; never interpret a wear value or
    # its raw float bits as an unknown paintkit.
    for attr in asset.get("attributes", []) or []:
        if not isinstance(attr, dict) or str(attr.get("defindex")) != "749":
            continue
        raw = attr.get("value")
        if raw is None:
            raw = attr.get("float_value")
        number = _paintkit_number(raw)
        if number is not None and number > 1:
            name = local_data.PAINTKIT_NAMES_BY_ID.get(str(number))
            if name:
                return number, name
    return None, None


__all__ = [
    "_extract_paint",
    "_extract_wear",
    "_extract_wear_float",
    "_extract_pattern_seed",
    "_slug_to_paintkit_name",
    "_extract_paintkit",
    "resolve_wear",
]
