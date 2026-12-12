"""Local item identity, independent of provider availability.

SKU token ordering follows TF2Autobot/node-tf2-sku's fromObject format.
Only known attributes are encoded; instance counters and asset IDs are not
part of the trading SKU. This is separate from the stable artwork key.
"""
from .extractors_misc import _unsigned_integer, _score_type_value
from .. import local_data


def number(value, *, minimum=1, maximum=0xFFFFFFFF):
    result = _unsigned_integer(value)
    return result if result is not None and minimum <= result <= maximum else None


def attribute_number(attrs, ids, names=(), *, maximum=65535):
    for attr in attrs or []:
        if not isinstance(attr, dict):
            continue
        idx = number(attr.get("defindex"))
        schema = local_data.SCHEMA_ATTRIBUTES.get(idx, {}) or {}
        labels = {str(x or "").lower().replace("_", " ") for x in (
            attr.get("name"), attr.get("attribute_class"),
            schema.get("name"), schema.get("attribute_class"),
        )}
        if idx not in ids and not labels.intersection(names):
            continue
        result = number(attr.get("float_value"), maximum=maximum)
        if result is None:
            result = number(attr.get("value"), maximum=maximum)
        if result is None:
            result = _score_type_value(attr)
        if result is not None and 0 < result <= maximum:
            return result
    return None


def craft_number(asset):
    # Valve's unique craft index is not the item level or the original ID.
    direct = number(asset.get("craft_number", asset.get("craftnumber")))
    if direct is not None:
        return direct
    return attribute_number(asset.get("attributes"), {229}, ("unique craft index",),
                            maximum=65535)


def crate_series(asset, schema):
    for attrs in (asset.get("attributes"), schema.get("attributes")):
        value = attribute_number(attrs, {187}, ("set supply crate series",))
        if value is not None:
            return value
    # AutoBot's bulk map is defindex -> series, not series -> item name.
    defindex = number(asset.get("defindex"))
    return number(local_data.CRATE_SERIES_BY_DEFINDEX.get(str(defindex)))


def tool_target(asset, schema):
    name = str(schema.get("item_name") or schema.get("name") or "").casefold()
    if not any(word in name for word in ("strangifier", "unusualifier")):
        return None
    for attrs in (asset.get("attributes"), schema.get("attributes")):
        target = attribute_number(attrs, set(), ("tool target item", "tool target item defindex"))
        if target:
            return target
    return None


def canonical_sku(item, quality_id, *, tradable=True, paint_id=None):
    defindex = number(item.get("defindex"))
    quality = number(quality_id, minimum=0, maximum=255)
    if defindex is None or quality is None:
        return None
    parts = [str(defindex), str(quality)]

    def append(prefix, value, *, minimum=1, maximum=0xFFFFFFFF):
        parsed = number(value, minimum=minimum, maximum=maximum)
        if parsed is not None:
            parts.append(f"{prefix}{parsed}")

    append("u", item.get("unusual_effect_id"))
    if item.get("is_australium"):
        parts.append("australium")
    append("n", item.get("craft_number"))
    append("c", item.get("crate_series"))
    if item.get("craftable") is False:
        parts.append("uncraftable")
    if not tradable:
        parts.append("untradable")
    append("w", item.get("wear_id"), maximum=5)
    append("pk", item.get("paintkit_id"), minimum=0)
    if quality != 11 and item.get("is_strange"):
        parts.append("strange")
    append("kt-", item.get("killstreak_tier"), maximum=3)
    if item.get("is_festivized"):
        parts.append("festive")
    append("td-", item.get("target_weapon_defindex"))
    append("od-", item.get("output_defindex"))
    append("oq-", item.get("output_quality"))
    append("p", paint_id, maximum=0xFFFFFF)
    return ";".join(parts)
