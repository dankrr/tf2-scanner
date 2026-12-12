import importlib
import asyncio
import time
import pytest


@pytest.mark.asyncio
async def test_fetch_many_concurrent(monkeypatch, app):
    mod = importlib.import_module("app")

    async def fake_build(id_):
        await asyncio.sleep(0.05)
        return {
            "steamid": id_,
            "avatar": "",
            "username": id_,
            "playtime": 0,
            "status": "parsed",
            "items": [],
        }

    monkeypatch.setattr(mod, "build_user_data_async", fake_build)

    with app.test_request_context():
        start = time.perf_counter()
        completed, failed, failed_ids = await mod.fetch_and_process_many(
            ["1", "2", "3"]
        )
        duration = time.perf_counter() - start
    assert len(completed) == 3
    assert failed == []
    assert failed_ids == []
    assert duration < 0.15


@pytest.mark.asyncio
async def test_api_users_returns_html(monkeypatch, async_client):
    mod = importlib.import_module("app")

    async def fake_fetch(ids):
        return [f"<div>{i}</div>" for i in ids], [], []

    monkeypatch.setattr(mod, "fetch_and_process_many", fake_fetch)

    monkeypatch.setattr(mod.sac, "convert_to_steam64", lambda x: x)

    resp = await async_client.post("/api/users", json={"ids": ["1", "2"]})
    assert resp.status_code == 200
    data = resp.json()
    assert data == {
        "completed": ["<div>1</div>", "<div>2</div>"],
        "failed": [],
        "invalid": 0,
    }


@pytest.mark.asyncio
async def test_api_users_skips_invalid_ids(monkeypatch, async_client):
    mod = importlib.import_module("app")

    async def fake_fetch(ids):
        return [f"<div>{i}</div>" for i in ids], [], []

    def fake_convert(raw):
        if raw == "bad":
            raise ValueError("bad id")
        return raw

    monkeypatch.setattr(mod, "fetch_and_process_many", fake_fetch)
    monkeypatch.setattr(mod.sac, "convert_to_steam64", fake_convert)

    resp = await async_client.post("/api/users", json={"ids": ["1", "bad", "2"]})
    assert resp.status_code == 200
    assert resp.json() == {
        "completed": ["<div>1</div>", "<div>2</div>"],
        "failed": [],
        "invalid": 1,
    }


@pytest.mark.asyncio
async def test_fetch_many_deduplicates(monkeypatch, app):
    mod = importlib.import_module("app")

    calls = []

    async def fake_build(id_):
        calls.append(id_)
        return {
            "steamid": id_,
            "avatar": "",
            "username": id_,
            "playtime": 0,
            "status": "parsed",
            "items": [],
        }

    monkeypatch.setattr(mod, "build_user_data_async", fake_build)

    with app.test_request_context():
        completed, failed, failed_ids = await mod.fetch_and_process_many(
            [
                "1",
                "1",
                "2",
                "2",
            ]
        )

    assert len(completed) == 2
    assert failed == []
    assert failed_ids == []
    assert calls == ["1", "2"]


@pytest.mark.asyncio
async def test_fetch_many_retains_failed_players(monkeypatch, app):
    mod = importlib.import_module("app")

    async def fake_build(sid):
        if sid == "1":
            return None
        if sid == "2":
            raise RuntimeError("upstream failure")
        return {
            "steamid": sid, "username": sid, "avatar": "",
            "playtime": 0, "status": "parsed", "items": [],
        }

    monkeypatch.setattr(mod, "build_user_data_async", fake_build)
    with app.test_request_context():
        completed, failed, failed_ids = await mod.fetch_and_process_many(
            ["1", "2", "3"]
        )
        retry = await mod.fetch_and_process_single_user(1)
    assert len(completed) == 1
    assert len(failed) == 2
    assert failed_ids == ["1", "2"]
    assert 'id="user-1"' in retry


@pytest.mark.asyncio
async def test_api_users_requires_object(async_client):
    response = await async_client.post("/api/users", json=["1"])
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_batch_uses_single_summary_request(monkeypatch, app):
    mod = importlib.import_module("app")
    calls = []
    active = 0
    peak = 0

    async def summaries(ids):
        calls.append(list(ids))
        return [{"steamid": sid, "personaname": sid} for sid in ids]

    async def playtime(sid):
        return 1.0

    async def inventory(sid):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0)
        active -= 1
        return {"items": [], "status": "parsed"}

    monkeypatch.setattr(mod, "TEST_MODE", False)
    monkeypatch.setattr(mod.sac, "get_player_summaries_async", summaries)
    monkeypatch.setattr(mod.sac, "get_tf2_playtime_hours_async", playtime)
    monkeypatch.setattr(mod, "fetch_inventory", inventory)
    ids = [str(i) for i in range(24)]
    with app.test_request_context():
        completed, failed, _ = await mod.fetch_and_process_many(ids)
    assert len(completed) == 24
    assert failed == []
    assert calls == [ids]
    assert 1 < peak <= 6


def test_stream_delivers_fast_player_before_slow_player(monkeypatch, app):
    import json

    mod = importlib.import_module("app")
    release = None
    completed = []

    async def fake_build(sid):
        nonlocal release
        if sid == "1":
            release = asyncio.Event()
            await asyncio.wait_for(release.wait(), timeout=5)
        completed.append(sid)
        return {"steamid": sid, "username": sid, "avatar": "",
                "playtime": 0, "status": "parsed", "items": []}

    monkeypatch.setattr(mod, "build_user_data_async", fake_build)
    monkeypatch.setattr(mod.sac, "convert_to_steam64", lambda x: x)
    with app.test_client() as client:
        response = client.post("/api/users/stream", json={"ids": ["1", "2"]}, buffered=False)
        assert response.status_code == 200
        assert response.mimetype == "application/x-ndjson"
        chunks = iter(response.response)
        start = next(chunks)
        assert start.endswith(b"\n")
        assert json.loads(start)["type"] == "start"
        first = json.loads(next(chunks))
        assert first["steamid"] == "2"
        assert completed == ["2"]
        release.set()
        second = json.loads(next(chunks))
        assert second["steamid"] == "1"
        assert json.loads(next(chunks))["type"] == "done"
        response.close()


@pytest.mark.asyncio
async def test_hypercorn_delivers_first_card_over_http(monkeypatch, app):
    """Use real loopback HTTP, not the buffering WsgiToAsgi test transport."""
    import json
    import socket
    import threading
    import httpx
    from hypercorn.asyncio import serve
    from hypercorn.config import Config

    mod = importlib.import_module("app")
    release = threading.Event()
    slow_finished = threading.Event()

    async def fake_build(sid):
        if sid == "1":
            if not await asyncio.to_thread(release.wait, 8):
                raise RuntimeError("Slow-player gate timed out")
            slow_finished.set()
        return {"steamid": sid, "username": sid, "avatar": "",
                "playtime": 0, "status": "parsed", "items": []}

    monkeypatch.setattr(mod, "build_user_data_async", fake_build)
    monkeypatch.setattr(mod.sac, "convert_to_steam64", lambda x: x)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = Config()
    config.bind = [f"127.0.0.1:{port}"]
    stop = asyncio.Event()
    server = asyncio.create_task(serve(app, config, shutdown_trigger=stop.wait))
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            for attempt in range(100):
                try:
                    await client.get(f"http://127.0.0.1:{port}/api/constants")
                    break
                except httpx.ConnectError:
                    await asyncio.sleep(0.02)
            else:
                pytest.fail("Hypercorn did not start")
            async with client.stream(
                "POST", f"http://127.0.0.1:{port}/api/users/stream",
                json={"ids": ["1", "2"]},
            ) as response:
                assert response.status_code == 200
                events = response.aiter_lines()
                assert json.loads(await anext(events))["type"] == "start"
                assert json.loads(await anext(events))["steamid"] == "2"
                assert not slow_finished.is_set()
                release.set()
                assert json.loads(await anext(events))["steamid"] == "1"
                assert json.loads(await anext(events))["type"] == "done"
    finally:
        release.set()
        stop.set()
        await asyncio.wait_for(server, timeout=10)


@pytest.mark.asyncio
async def test_local_inventory_enrichment_does_not_block_other_players(monkeypatch, app):
    import threading
    mod = importlib.import_module("app")
    started, release = threading.Event(), threading.Event()
    async def fetch(sid):
        return "parsed", {"items": [{"id": sid}]}
    def process(data, valuation_service=None):
        sid = data["items"][0]["id"]
        if sid == "slow":
            started.set()
            assert release.wait(5)
        return [{"id": sid}]
    monkeypatch.setattr(mod, "TEST_MODE", False)
    monkeypatch.setattr(mod.sac, "fetch_inventory_async", fetch)
    monkeypatch.setattr(mod.ip, "get_valuation_service", lambda: None)
    monkeypatch.setattr(mod.ip, "process_inventory", process)
    slow = asyncio.create_task(mod.fetch_inventory("slow"))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        result = await asyncio.wait_for(mod.fetch_inventory("fast"), 2)
        assert result["items"] == [{"id": "fast"}]
        assert not slow.done()
    finally:
        release.set()
        await slow


def test_progressive_batches_arrive_before_remaining_enrichment(monkeypatch, app):
    import json
    import threading
    mod = importlib.import_module("app")
    release = threading.Event()
    first_done = threading.Event()
    second_done = threading.Event()
    async def raw(sid):
        return "parsed", {"items": [{"id": 1}, {"id": 2}]}
    async def summary(sid):
        return {"username": sid, "avatar": "", "playtime": 0, "profile": ""}
    def enrich(data, valuation_service=None):
        if data["items"][0]["id"] == 2:
            assert release.wait(5)
            second_done.set()
        else:
            first_done.set()
        return []
    monkeypatch.setattr(mod, "TEST_MODE", False)
    monkeypatch.setattr(mod, "ITEM_STREAM_BATCH", 1)
    monkeypatch.setattr(mod.sac, "convert_to_steam64", lambda x: x)
    monkeypatch.setattr(mod.sac, "fetch_inventory_async", raw)
    monkeypatch.setattr(mod, "get_player_summary", summary)
    monkeypatch.setattr(mod.ip, "get_valuation_service", lambda: None)
    monkeypatch.setattr(mod.ip, "enrich_inventory", enrich)
    with app.test_client() as client:
        response = client.post("/api/users/stream", json={"ids":["1"],"progressive":True}, buffered=False)
        try:
            events = iter(response.response)
            assert json.loads(next(events))["type"] == "start"
            assert json.loads(next(events))["type"] == "preview"
            first = json.loads(next(events))
            assert first["type"] == "items" and first["processed"] == 1
            assert first_done.is_set() and not second_done.is_set()
            release.set()
            assert json.loads(next(events))["processed"] == 2
            assert json.loads(next(events))["type"] == "card"
            assert json.loads(next(events))["type"] == "done"
        finally:
            release.set()
            response.close()


def test_steam_community_artwork_stays_removed(app):
    with app.test_client() as client:
        assert client.post("/api/artwork", json={}).status_code == 404
        assert client.get("/static/artwork.js").status_code == 404
