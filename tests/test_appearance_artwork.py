import httpx
import pytest
from utils import appearance_artwork as art

@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(art, "CACHE_PATH", tmp_path / "appearances.sqlite3")

def decorated(**overrides):
    return {"defindex": "15046", "paintkit_id": 46, "wear_id": 1,
            "composite_name": "Black Dahlia Pistol", **overrides}

def test_scope_and_identity():
    assert art.appearance({"defindex": "22", "is_festivized": True}) is None
    assert art.appearance({"defindex": "22", "base_name": "Pistol"}) is None
    assert art.appearance({"defindex": "30000", "paint_name": "Pink"}) is None
    a = art.appearance(decorated())
    assert a == {"sku": "15046;15;pk46;w1", "names": [
        "Black Dahlia Pistol (Factory New)", "Strange Black Dahlia Pistol (Factory New)"]}
    assert art.appearance(decorated(id=123, killstreak_tier=3)) == a
    assert art.appearance(decorated(wear_id=2))["sku"] != a["sku"]
    assert art.appearance(decorated(is_festivized=True))["sku"] == "15046;15;festive;pk46;w1"
    assert art.appearance(decorated(wear_id=None)) is None

def test_australium_and_tool():
    assert art.appearance({"defindex": "205", "is_australium": True, "base_name": "The Rocket Launcher"}) == {
        "sku": "205;11;australium", "names": ["Strange Australium Rocket Launcher", "Australium Rocket Launcher"]}
    assert art.appearance(decorated(defindex=17232, is_war_paint_tool=True, paintkit_name="Totally Boned"))["names"][0] == "Totally Boned War Paint (Factory New)"

def test_exact_catalog_match_and_shared_cache(cache, monkeypatch):
    monkeypatch.setattr(art, "_scrap", lambda *a: (None, "miss"))
    monkeypatch.setattr(art, "_pricedb", lambda *a: (None, "miss"))
    calls = []
    def get(url, **kwargs):
        calls.append(url)
        return httpx.Response(200, json={"items": [
            {"appid": 440, "market_hash_name": "Black Dahlia Pistol (Minimal Wear)", "icon": "wrongwrongwrong"},
            {"appid": 440, "market_hash_name": "Black Dahlia Pistol (Factory New)", "icon": "righticon12345"},
        ]})
    monkeypatch.setattr(art.httpx, "get", get)
    first = art.lookup([decorated()])
    assert first["images"]["15046;15;pk46;w1"]["url"] == art.CDN + "righticon12345"
    assert art.lookup([decorated(id=99)]) == first
    assert len(calls) == 1

def test_pricedb_fallback_and_rate_limit(cache, monkeypatch):
    monkeypatch.setattr(art, "_scrap", lambda *a: (None, "miss"))
    monkeypatch.setattr(art.httpx, "get", lambda *a, **k: httpx.Response(429, headers={"Retry-After": "900"}))
    from contextlib import contextmanager
    @contextmanager
    def stream(*a, **k):
        yield httpx.Response(302, headers={"location": "https://scrap.tf/img/items/warpaint/Pistol_46_1_0.png"})
    monkeypatch.setattr(art.httpx, "stream", stream)
    assert art.lookup([decorated()])["images"]["15046;15;pk46;w1"]["source"] == "pricedb"
    assert art.lookup([decorated(wear_id=2)])["status"] in ("more", "deferred", "paced")

def test_reject_unsafe_or_generic_urls():
    assert not art.safe_url("https://scrap.tf.evil.example/img/items/abc.png")
    assert not art.safe_url("https://media.steampowered.com/apps/440/icons/stock.png")
    assert not art.safe_url("https://scrap.tf/img/items/warpaint/a.png?redirect=x")

def test_ordinary_items_never_invoke_provider(app, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("ordinary items must not reach artwork provider")
    monkeypatch.setenv("TF2_VARIANT_IMAGES", "live")
    monkeypatch.setattr(art, "lookup", fail)
    with app.test_client() as client:
        result = client.post("/api/appearance-artwork", json={"items": [{"defindex": "22", "is_festivized": True}]})
        assert result.status_code == 200
        assert result.json == {"images": {}, "status": "complete", "remaining": 0}


def test_one_catalog_request_resolves_all_wears_and_cache_only(cache, monkeypatch):
    monkeypatch.setattr(art, "_scrap", lambda *a: (None, "miss"))
    calls = []
    def get(url, **kwargs):
        calls.append(kwargs["params"])
        return httpx.Response(200, json={"items": [
            {"appid": 440, "market_hash_name": "Black Dahlia Pistol (Factory New)", "icon": "factoryicon12345"},
            {"appid": 440, "market_hash_name": "Black Dahlia Pistol (Minimal Wear)", "icon": "minimalicon12345"},
        ]})
    monkeypatch.setattr(art.httpx, "get", get)
    monkeypatch.setattr(art, "_pricedb", lambda *a: (None, "miss"))
    items = [decorated(), decorated(wear_id=2)]
    assert art.lookup(items, resolve=False)["remaining"] == 2
    assert not calls
    result = art.lookup(items)
    assert result["remaining"] == 0
    assert len(result["images"]) == 2
    assert calls[0]["q"] == "Black Dahlia Pistol"
    assert len(calls) == 1
    assert len(art.lookup(items, resolve=False)["images"]) == 2
    assert len(calls) == 1


def test_modes_prevent_upstream_lookup(app, monkeypatch):
    item = decorated()
    calls = []
    def lookup(items, *, resolve):
        calls.append(resolve)
        return {"images": {}, "status": "complete", "pending": []}
    monkeypatch.setattr(art, "lookup", lookup)
    with app.test_client() as client:
        monkeypatch.setenv("TF2_VARIANT_IMAGES", "off")
        assert client.post("/api/appearance-artwork", json={"items":[item],"resolve":True}).json["status"] == "disabled"
        assert calls == []
        monkeypatch.setenv("TF2_VARIANT_IMAGES", "cache")
        client.post("/api/appearance-artwork", json={"items":[item],"resolve":True})
        assert calls == [False]
        monkeypatch.setenv("TF2_VARIANT_IMAGES", "live")
        client.post("/api/appearance-artwork", json={"items":[item],"resolve":True})
        assert calls == [False, True]


def test_direct_scrap_provider_and_cache(cache, monkeypatch):
    from contextlib import contextmanager
    calls = []
    @contextmanager
    def stream(method, url, **kwargs):
        calls.append(url)
        assert kwargs["follow_redirects"] is False
        yield httpx.Response(200, headers={"content-type": "image/png"},
                             content=art.PNG_MAGIC + b"test-image")
    monkeypatch.setattr(art.httpx, "stream", stream)
    def fail(*args, **kwargs):
        raise AssertionError("No catalog or PriceDB calls on direct Scrap hit")
    monkeypatch.setattr(art, "_pricedb", fail)
    monkeypatch.setattr(art, "_catalog", fail)
    item = decorated(is_festivized=True)
    assert art.lookup([item], resolve=False)["remaining"] == 1
    assert calls == []
    result = art.lookup([item])
    assert result["images"]["15046;15;festive;pk46;w1"] == {
        "url": "https://scrap.tf/img/items/warpaint/15046_46_1_1.png",
        "source": "scrap.tf",
    }
    assert art.lookup([item]) == result
    assert len(calls) == 1


def test_direct_scrap_rejects_non_png_and_honors_rate_limit(cache, monkeypatch):
    from contextlib import contextmanager
    with art._db() as db:
        @contextmanager
        def html(*args, **kwargs):
            yield httpx.Response(200, headers={"content-type": "image/png"}, content=b"not a PNG")
        monkeypatch.setattr(art.httpx, "stream", html)
        assert art._scrap(db, "15046;15;pk46;w1") == (None, "miss")
        assert art._scrap(db, "205;11;australium") == (None, "miss")
        db.execute("UPDATE provider_budget SET next_at=0")
        db.commit()
        @contextmanager
        def limited(*args, **kwargs):
            yield httpx.Response(429, headers={"Retry-After": "900"})
        monkeypatch.setattr(art.httpx, "stream", limited)
        assert art._scrap(db, "15046;15;pk46;w2") == (None, "deferred")
        assert art._scrap(db, "15046;15;pk46;w3") == (None, "deferred")
