import importlib
from pathlib import Path

import pytest

from utils import runtime_refresh as rr


def test_currency_validation():
    assert rr._currency_data({"response": {"success": 1, "currencies": {
        "keys": {"price": {"value_raw": 65}}
    }}})["keys"]["price"]["value_raw"] == 65
    for bad in ({}, {"response": {"success": 0}}, {"response": {"currencies": {
        "keys": {"price": {"value_raw": 0}}
    }}}):
        with pytest.raises(ValueError):
            rr._currency_data(bad)


def test_refresh_route_requires_explicit_same_origin_request(app, monkeypatch):
    calls = []
    monkeypatch.setattr(rr, "refresh_now", lambda: calls.append(True) or {
        "schema_files": 13, "price_entries": 100, "updated_at": 123})
    with app.test_client() as client:
        assert client.post("/api/cache/refresh", json={"refresh": True}).status_code == 403
        headers = {"X-TF2-Refresh": "1"}
        assert client.post("/api/cache/refresh", json={"refresh": True},
                           headers={**headers, "Origin": "https://other.example"}).status_code == 403
        assert client.post("/api/cache/refresh", json={}, headers=headers).status_code == 400
        response = client.post("/api/cache/refresh", json={"refresh": True}, headers=headers)
        assert response.status_code == 200
        assert response.json["price_entries"] == 100
        assert calls == [True]


@pytest.mark.parametrize("exc,code", [(rr.RefreshBusy, 409), (rr.RefreshCooldown, 429), (RuntimeError, 502)])
def test_refresh_route_errors_are_safe(app, monkeypatch, exc, code):
    def fail():
        raise exc("private details must not reach the client")
    monkeypatch.setattr(rr, "refresh_now", fail)
    with app.test_client() as client:
        response = client.post("/api/cache/refresh", json={"refresh": True},
                               headers={"X-TF2-Refresh": "1"})
    assert response.status_code == code
    assert "private details" not in response.json["error"]


def test_failed_download_does_not_publish(monkeypatch):
    monkeypatch.setattr(rr, "_last_attempt", None)
    async def fail(stage):
        raise RuntimeError("upstream failure")
    monkeypatch.setattr(rr, "_download_fresh", fail)
    def unexpected(*args):
        raise AssertionError("Must not publish failed download")
    monkeypatch.setattr(rr, "_publish", unexpected)
    with pytest.raises(RuntimeError):
        rr.refresh_now()
    with pytest.raises(rr.RefreshCooldown):
        rr.refresh_now()


def test_publication_failure_restores_disk_and_runtime(tmp_path, monkeypatch):
    target = tmp_path / "live.json"
    source = tmp_path / "new.json"
    target.write_text('{"old": 1}')
    source.write_text('{"new": 2}')
    old = {"old": {}}
    monkeypatch.setattr(rr.local_data, "ITEMS_BY_DEFINDEX", old)
    previous_service = rr.valuation_service._default_service
    def fail(**kwargs):
        rr.local_data.ITEMS_BY_DEFINDEX = {"new": {}}
        raise ValueError("bad schema")
    monkeypatch.setattr(rr.local_data, "load_files", fail)
    with pytest.raises(ValueError):
        rr._publish(tmp_path, {target: source}, {})
    assert target.read_text() == '{"old": 1}'
    assert rr.local_data.ITEMS_BY_DEFINDEX is old
    assert rr.valuation_service._default_service is previous_service


def test_concurrent_readers_and_publication_guard():
    from threading import Thread, Event
    from utils.runtime_data import read_runtime_data, write_runtime_data
    entered = Event()
    release = Event()
    written = Event()
    def reader():
        with read_runtime_data():
            entered.set()
            assert release.wait(3)
    def writer():
        with write_runtime_data():
            written.set()
    t = Thread(target=reader)
    t.start()
    assert entered.wait(2)
    with read_runtime_data():
        with read_runtime_data():
            pass
    w = Thread(target=writer)
    w.start()
    assert not written.wait(.05)
    release.set()
    t.join(2)
    w.join(2)
    assert written.is_set()
