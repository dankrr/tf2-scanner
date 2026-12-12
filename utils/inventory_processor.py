"""Backward-compatible inventory processing API.

Historically, callers imported enrichment helpers from
``utils.inventory_processor``. The implementation now lives in
``utils.inventory`` modules, but this shim preserves public symbols and
monkeypatch behavior used by tests and external scripts.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .valuation_service import ValuationService, get_valuation_service
from .inventory.api import run_enrichment_test, enrich_inventory as _enrich, sort_inventory
from .inventory.processor import _process_item
from .inventory.extractors_misc import _PARTS_BY_ID
from .inventory.extractors_paint_and_wear import _extract_paintkit
from .inventory.maps_and_constants import QUALITY_MAP


def enrich_inventory(
    data: Dict[str, Any],
    valuation_service: ValuationService | None = None,
) -> List[Dict[str, Any]]:
    """Return inventory items enriched with schema, badges, and pricing."""

    if valuation_service is None:
        valuation_service = get_valuation_service()

    return _enrich(
        data,
        valuation_service,
        process_item=_process_item,
        parts_by_id=_PARTS_BY_ID,
    )


def process_inventory(
    data: Dict[str, Any],
    valuation_service: ValuationService | None = None,
) -> List[Dict[str, Any]]:
    """Return enriched items sorted by descending price then item name."""

    if valuation_service is None:
        valuation_service = get_valuation_service()
    items = enrich_inventory(data, valuation_service)
    return sort_inventory(items)


__all__ = [
    "QUALITY_MAP",
    "_extract_paintkit",
    "enrich_inventory",
    "process_inventory",
    "run_enrichment_test",
    "get_valuation_service",
]
