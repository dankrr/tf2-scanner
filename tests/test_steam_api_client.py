import types
import pytest

from utils import steam_api_client as sac


@pytest.mark.asyncio
async def test_get_player_summaries(monkeypatch):
    monkeypatch.setattr(sac, "STEAM_API_KEY", "x")
    payload = {"response": {"players": [{"steamid": "1", "personaname": "Bob"}]}}

    class DummyAsyncClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            pass

        async def get(self, *_a, **_k):
            return types.SimpleNamespace(
                json=lambda: payload,
                status_code=200,
                raise_for_status=lambda: None,
            )

    monkeypatch.setattr(sac.httpx, "AsyncClient", DummyAsyncClient)
    players = await sac.get_player_summaries_async(["1"])
    assert players == payload["response"]["players"]


@pytest.mark.asyncio
async def test_get_tf2_playtime_hours(monkeypatch):
    monkeypatch.setattr(sac, "STEAM_API_KEY", "x")
    payload = {"response": {"games": [{"appid": 440, "playtime_forever": 90}]}}

    class DummyAsyncClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            pass

        async def get(self, *_a, **_k):
            return types.SimpleNamespace(
                json=lambda: payload,
                status_code=200,
                raise_for_status=lambda: None,
            )

    monkeypatch.setattr(sac.httpx, "AsyncClient", DummyAsyncClient)
    hours = await sac.get_tf2_playtime_hours_async("1")
    assert hours == 1.5


def test_convert_vanity_to_steam64(monkeypatch):
    monkeypatch.setattr(sac, "STEAM_API_KEY", "x")

    class DummyClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def get(self, *_a, **_k):
            return types.SimpleNamespace(
                status_code=200,
                json=lambda: {
                    "response": {"success": 1, "steamid": "76561197960287930"}
                },
            )

    monkeypatch.setattr(sac.httpx, "Client", DummyClient)
    assert sac.convert_to_steam64("gaben") == "76561197960287930"


@pytest.mark.asyncio
async def test_scan_reuses_client(monkeypatch):
    created = []

    class Client:
        def __init__(self, **kwargs):
            created.append(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    monkeypatch.setattr(sac.httpx, "AsyncClient", Client)
    async with sac.scan_http_client():
        async with sac._http_client(10) as first:
            pass
        async with sac._http_client(20) as second:
            pass
        assert first is second
    assert len(created) == 1
    async with sac._http_client(10) as outside:
        assert outside is not first


@pytest.mark.asyncio
async def test_full_scan_request_count(monkeypatch, app):
    """Exercise the actual Steam HTTP client against a deterministic fixture."""
    import importlib
    import httpx

    mod = importlib.import_module("app")
    counts = {"summary": 0, "inventory": 0, "playtime": 0}

    def handler(request):
        path = request.url.path
        if "GetPlayerSummaries" in path:
            counts["summary"] += 1
            ids = request.url.params["steamids"].split(",")
            return httpx.Response(200, json={"response": {"players": [
                {"steamid": sid, "personaname": "Fixture " + sid} for sid in ids
            ]}})
        if "GetPlayerItems" in path:
            counts["inventory"] += 1
            return httpx.Response(200, json={"result": {"status": 1, "items": []}})
        if "GetOwnedGames" in path:
            counts["playtime"] += 1
            return httpx.Response(200, json={"response": {"games": [
                {"appid": 440, "playtime_forever": 120}
            ]}})
        raise AssertionError("Unexpected upstream request")

    original = httpx.AsyncClient
    monkeypatch.setattr(sac, "STEAM_API_KEY", "fixture")
    monkeypatch.setattr(mod, "TEST_MODE", False)
    monkeypatch.setattr(
        sac.httpx, "AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    ids = [str(76561197960265728 + index) for index in range(24)]
    with app.test_request_context():
        completed, failed, _ = await mod.fetch_and_process_many(ids)
    assert len(completed) == 24
    assert failed == []
    assert counts == {"summary": 1, "inventory": 24, "playtime": 24}
