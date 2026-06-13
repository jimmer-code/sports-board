from __future__ import annotations

from wc_apifootball import fetch_account_status


def test_fetch_account_status_aggregates_all_configured_keys(monkeypatch):
    monkeypatch.setenv("APIFOOTBALL_KEY", "key-a")
    monkeypatch.setenv("APIFOOTBALL_KEYS", "key-a,key-b")

    class FakeResponse:
        status_code = 200

        def __init__(self, current: int):
            self.current = current

        def json(self):
            return {
                "errors": [],
                "response": {
                    "requests": {
                        "current": self.current,
                        "limit_day": 100,
                    },
                },
            }

    def fake_get(url, *, headers, timeout):
        assert url.endswith("/status")
        assert timeout == 15.0
        key = headers["x-apisports-key"]
        return FakeResponse(95 if key == "key-a" else 0)

    monkeypatch.setattr("wc_apifootball.httpx.get", fake_get)

    status, source = fetch_account_status()

    assert source["status"] == "ok"
    assert source["credentialCount"] == 2
    assert status["requests"] == {
        "current": 95,
        "limit_day": 200,
        "remaining_day": 105,
    }
    assert status["accounts"] == [
        {"keyIndex": 0, "requests": {"current": 95, "limit_day": 100, "remaining_day": 5}},
        {"keyIndex": 1, "requests": {"current": 0, "limit_day": 100, "remaining_day": 100}},
    ]
