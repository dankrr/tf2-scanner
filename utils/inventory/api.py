from typing import Any, Dict, List
import json
from pathlib import Path

from .. import local_data
from ..runtime_data import read_runtime_data

from ..valuation_service import ValuationService, get_valuation_service
from .processor import _process_item


@read_runtime_data()
def enrich_inventory(
    data: Dict[str, Any],
    valuation_service: ValuationService | None = None,
    *,
    process_item=None,
    parts_by_id=None,
) -> List[Dict[str, Any]]:
    """Return a list of inventory items enriched with schema info.

    Parameters
    ----------
    data:
        Inventory payload from Steam.
    valuation_service:
        Optional :class:`ValuationService` used to look up prices. Defaults to
        :func:`~utils.valuation_service.get_valuation_service`, which provides
        a singleton service.
    """
    if valuation_service is None:
        valuation_service = get_valuation_service()
    process_item = _process_item if process_item is None else process_item
    items_raw = data.get("items")
    if not isinstance(items_raw, list):
        return []

    items: List[Dict[str, Any]] = []

    for asset in items_raw:
        item = process_item(asset, valuation_service)
        if not item:
            continue

        spells_raw = item.get("spells", [])
        if isinstance(spells_raw, dict):
            spells_list = spells_raw.get("list", [])
        elif isinstance(spells_raw, list):
            spells_list = spells_raw
        else:
            spells_list = []

        item["modal_spells"] = spells_list
        item["spells"] = spells_list  # backward compatibility for JS
        items.append(item)

    return items


def process_inventory(
    data: Dict[str, Any],
    valuation_service: ValuationService | None = None,
) -> List[Dict[str, Any]]:
    """Return enriched items sorted by descending price."""
    if valuation_service is None:
        valuation_service = get_valuation_service()
    items = enrich_inventory(data, valuation_service)

    return sort_inventory(items)


def sort_inventory(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    def _sort_key(item: Dict[str, Any]) -> tuple[float, str]:
        price_info = item.get("price") or {}
        value = price_info.get("value_raw", 0) or 0
        return -float(value), item.get("name", "")

    return sorted(items, key=_sort_key)


def run_enrichment_test(path: str | None = None) -> None:
    """Load a local inventory JSON file, enrich it, and print the result.

    This helper is intended for manual debugging of the enrichment logic. It
    loads ``converted.json`` next to this module (or the file provided via
    ``path``), processes the inventory with :func:`process_inventory`, and
    prints the enriched items as pretty JSON.
    """

    if path is None:
        file_path = Path(__file__).with_name("converted.json")
    else:
        file_path = Path(path)

    if not file_path.exists():
        print(f"File not found: {file_path}")
        return

    local_data.load_files(verbose=True)
    with file_path.open() as f:
        raw = json.load(f)

    items = process_inventory(raw)
    print(json.dumps(items, indent=2))


__all__ = [
    "enrich_inventory",
    "process_inventory",
    "run_enrichment_test",
    "get_valuation_service",
]
