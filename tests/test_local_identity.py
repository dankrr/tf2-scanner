from utils.inventory.identity import canonical_sku, craft_number, crate_series, tool_target
from utils import local_data


def test_sku_public_format():
    assert canonical_sku({"defindex": 30863, "unusual_effect_id": 261}, 5) == "30863;5;u261"
    item = {"defindex": 22, "is_strange": True, "is_festivized": True,
            "craftable": False, "wear_id": 2, "paintkit_id": 350,
            "killstreak_tier": 3, "craft_number": 9}
    assert canonical_sku(item, 15) == "22;15;n9;uncraftable;w2;pk350;strange;kt-3;festive"
    assert canonical_sku({"defindex": 205, "is_australium": True, "is_strange": True}, 11) == "205;11;australium"
    assert canonical_sku({"defindex": 5681, "paintkit_id": 0, "wear_id": 1}, 15) == "5681;15;w1;pk0"
    assert canonical_sku({"defindex": 5022, "crate_series": 1}, 6, tradable=False) == "5022;6;c1;untradable"
    assert canonical_sku({"defindex": 6527, "target_weapon_defindex": 205}, 6, paint_id=3100495) == "6527;6;td-205;p3100495"


def test_collectible_attributes(monkeypatch):
    monkeypatch.setattr(local_data, "SCHEMA_ATTRIBUTES", {229: {"name":"unique craft index"}})
    monkeypatch.setattr(local_data, "CRATE_SERIES_BY_DEFINDEX", {"5022": "3"})
    assert craft_number({"attributes":[{"defindex":"229","float_value":12}]}) == 12
    assert craft_number({"level": 12}) is None
    assert crate_series({"defindex": 5022}, {}) == 3
    assert crate_series({"defindex": 5022, "attributes":[{"defindex":187,"value":1088421888}]}, {}) == 7
    assert crate_series({"defindex": 5022}, {"attributes":[{"name":"set supply crate series","value":8}]}) == 8
    assert tool_target({}, {"item_name":"Strangifier","attributes":[{"name":"tool target item","value":205}]}) == 205
    assert tool_target({}, {"item_name":"Rocket Launcher","attributes":[{"name":"tool target item","value":205}]}) is None
