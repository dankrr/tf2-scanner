from utils.valuation_service import ValuationService
from utils import local_data


def test_get_price_info():
    price_map = {
        (
            "Item",
            6,
            True,
            False,
            0,
            0,
        ): {"value_raw": 5.0, "currency": "metal"}
    }
    service = ValuationService(price_map=price_map)
    assert service.get_price_info("Item", 6, True) == {
        "value_raw": 5.0,
        "currency": "metal",
    }


def test_format_price(monkeypatch):
    price_map = {
        (
            "Item",
            6,
            True,
            False,
            0,
            0,
        ): {"value_raw": 50.0, "currency": "metal"}
    }
    service = ValuationService(price_map=price_map)
    local_data.CURRENCIES = {"keys": {"price": {"value_raw": 50.0}}}
    assert service.format_price("Item", 6, True) == "1 Key"


def test_killstreak_tier_lookup(monkeypatch):
    price_map = {
        (
            "Item",
            6,
            True,
            False,
            0,
            2,
        ): {"value_raw": 100.0, "currency": "keys"}
    }
    service = ValuationService(price_map=price_map)
    local_data.CURRENCIES = {"keys": {"price": {"value_raw": 50.0}}}
    assert service.format_price("Item", 6, True, killstreak_tier=2) == "2 Keys"


def test_rebuilds_stale_price_map(monkeypatch, tmp_path):
    import os
    from utils import valuation_service as module

    source = tmp_path / "prices.json"
    derived = tmp_path / "price_map.json"
    source.write_text("{}")
    derived.write_text("[]")
    os.utime(derived, ns=(1_000_000_000, 1_000_000_000))
    os.utime(source, ns=(2_000_000_000, 2_000_000_000))
    fresh = {("Item", 6, True, False, 0, 0): {"value_raw": 9.0}}
    monkeypatch.setattr(module, "PRICES_FILE", source)
    monkeypatch.setattr(module, "PRICE_MAP_FILE", derived)
    monkeypatch.setattr(module, "ensure_prices_cached", lambda: source)
    monkeypatch.setattr(module, "build_price_map", lambda path: fresh)
    service = module.ValuationService()
    assert service.get_price_info("Item", 6)["value_raw"] == 9.0
