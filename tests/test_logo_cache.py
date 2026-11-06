"""Offline tests for ``logo_cache`` / ``/api/logo`` (CONTRACT H1/H3)."""

from __future__ import annotations

import contextlib
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import cache_store
import logo_cache
import server

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"fake-logo-bytes"
LOGO_URL = "https://a.espncdn.com/i/teamlogos/{sport}/500/{abbr}.png"


def _stub_http_client():
    """Avoid httpx parsing the host no_proxy env (breaks on [::1])."""
    return contextlib.nullcontext(object())


def _teams_payload(sport: str, teams: list[tuple[str, str]], *, custom_href: str | None = None) -> dict:
    entries = []
    for index, (abbr, name) in enumerate(teams):
        href = custom_href if custom_href and index == 0 else LOGO_URL.format(sport=sport, abbr=abbr.lower())
        entries.append({
            "team": {
                "abbreviation": abbr,
                "displayName": name,
                "logos": [{"href": href}],
            }
        })
    return {"sports": [{"leagues": [{"teams": entries}]}]}


class _LogoTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._root = Path(self._temp_dir.name)
        self._cache_patch = patch.object(cache_store, "CACHE_DIR", self._root)
        self._cache_patch.start()

    def tearDown(self) -> None:
        self._cache_patch.stop()
        self._temp_dir.cleanup()

    def logo_path(self, sport: str, abbr: str) -> Path:
        return self._root / "logos" / sport / f"{abbr.lower()}.png"

    def write_logo(self, sport: str, abbr: str, content: bytes = PNG_BYTES) -> Path:
        path = self.logo_path(sport, abbr)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path


class ValidationTests(unittest.TestCase):
    def test_validates_and_normalizes(self) -> None:
        self.assertEqual(logo_cache.validate_logo_request("NBA", "PHI"), ("nba", "phi"))
        self.assertEqual(logo_cache.validate_logo_request("nhl", "tor.png"), ("nhl", "tor"))
        self.assertEqual(logo_cache.validate_logo_request("nhl", "UTAH"), ("nhl", "utah"))
        self.assertEqual(logo_cache.validate_logo_request("nba", "76ers"), ("nba", "76ers"))

    def test_invalid_sport(self) -> None:
        for sport in ("tennis", "mlb", "f1", "", "nba2"):
            with self.subTest(sport=sport):
                with self.assertRaises(ValueError):
                    logo_cache.validate_logo_request(sport, "phi")

    def test_invalid_abbr(self) -> None:
        for abbr in ("", "P", "TOOLONGXX", "ph-i", "phi png", "../etc"):
            with self.subTest(abbr=abbr):
                with self.assertRaises(ValueError):
                    logo_cache.validate_logo_request("nba", abbr)

    def test_source_url(self) -> None:
        self.assertEqual(
            logo_cache.source_url("nba", "PHI"),
            "https://a.espncdn.com/i/teamlogos/nba/500/phi.png",
        )


class CacheHitTests(_LogoTestCase):
    def test_hit_serves_file_without_network(self) -> None:
        self.write_logo("nba", "phi")
        client = server.app.test_client()
        with patch.object(logo_cache, "_fetch_logo_bytes", side_effect=AssertionError("must not fetch")):
            response = client.get("/api/logo/nba/phi.png")
        try:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data, PNG_BYTES)
            self.assertTrue(response.headers["Content-Type"].startswith("image/png"))
            self.assertEqual(response.headers["Cache-Control"], "public, max-age=31536000, immutable")
        finally:
            response.close()

    def test_case_insensitive_route(self) -> None:
        self.write_logo("nba", "phi")
        client = server.app.test_client()
        with patch.object(logo_cache, "_fetch_logo_bytes", side_effect=AssertionError("must not fetch")):
            response = client.get("/api/logo/NBA/PHI.png")
        try:
            self.assertEqual(response.status_code, 200)
        finally:
            response.close()

    def test_conditional_request_returns_304(self) -> None:
        self.write_logo("nba", "phi")
        client = server.app.test_client()
        first = client.get("/api/logo/nba/phi.png")
        try:
            etag = first.headers["ETag"]
        finally:
            first.close()
        second = client.get("/api/logo/nba/phi.png", headers={"If-None-Match": etag})
        try:
            self.assertEqual(second.status_code, 304)
        finally:
            second.close()


class CacheMissTests(_LogoTestCase):
    def test_miss_downloads_and_writes_atomically(self) -> None:
        calls: list[str] = []

        def fake_fetch(url: str) -> bytes:
            calls.append(url)
            return PNG_BYTES

        client = server.app.test_client()
        with patch.object(logo_cache, "_fetch_logo_bytes", side_effect=fake_fetch):
            response = client.get("/api/logo/nba/phi.png")
        try:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data, PNG_BYTES)
        finally:
            response.close()
        self.assertEqual(calls, ["https://a.espncdn.com/i/teamlogos/nba/500/phi.png"])
        path = self.logo_path("nba", "phi")
        self.assertTrue(path.is_file())
        self.assertEqual(path.read_bytes(), PNG_BYTES)
        self.assertEqual(list(path.parent.glob("*.tmp")), [])

    def test_second_request_hits_disk(self) -> None:
        client = server.app.test_client()
        with patch.object(logo_cache, "_fetch_logo_bytes", return_value=PNG_BYTES):
            first = client.get("/api/logo/nba/bos.png")
            first.close()
        with patch.object(logo_cache, "_fetch_logo_bytes", side_effect=AssertionError("must not fetch")):
            second = client.get("/api/logo/nba/bos.png")
        try:
            self.assertEqual(second.status_code, 200)
            self.assertEqual(second.data, PNG_BYTES)
        finally:
            second.close()

    def test_concurrent_requests_download_once(self) -> None:
        calls: list[str] = []

        def fake_fetch(url: str) -> bytes:
            calls.append(url)
            time.sleep(0.05)
            return PNG_BYTES

        results: list[Path] = []
        with patch.object(logo_cache, "_fetch_logo_bytes", side_effect=fake_fetch):
            threads = [
                threading.Thread(target=lambda: results.append(logo_cache.get_logo_file("nba", "phi")))
                for _ in range(5)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(results), 5)
        self.assertEqual({str(path) for path in results}, {str(self.logo_path("nba", "phi"))})
        self.assertTrue(self.logo_path("nba", "phi").is_file())


class FailureTests(_LogoTestCase):
    def test_upstream_failure_returns_404_no_store(self) -> None:
        client = server.app.test_client()
        with patch.object(logo_cache, "_fetch_logo_bytes", side_effect=logo_cache.LogoFetchError("down")):
            response = client.get("/api/logo/nba/zzz.png")
        try:
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        finally:
            response.close()
        self.assertFalse(self.logo_path("nba", "zzz").exists())

    def test_non_png_payload_is_rejected(self) -> None:
        client = server.app.test_client()
        with patch.object(logo_cache, "_fetch_logo_bytes", return_value=b"<html>not an image</html>"):
            response = client.get("/api/logo/nhl/tor.png")
        try:
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        finally:
            response.close()
        self.assertFalse(self.logo_path("nhl", "tor").exists())

    def test_invalid_sport_returns_400(self) -> None:
        response = server.app.test_client().get("/api/logo/tennis/phi.png")
        try:
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        finally:
            response.close()

    def test_invalid_abbr_returns_400(self) -> None:
        response = server.app.test_client().get("/api/logo/nba/TOOLONGXX.png")
        try:
            self.assertEqual(response.status_code, 400)
        finally:
            response.close()


class WarmTests(_LogoTestCase):
    def setUp(self) -> None:
        super().setUp()
        self._client_patch = patch.object(logo_cache, "_http_client", _stub_http_client)
        self._client_patch.start()

    def tearDown(self) -> None:
        self._client_patch.stop()
        super().tearDown()

    def _teams_by_url(self, mapping: dict[str, dict]):
        def fake_get_json(client, url, params=None):  # type: ignore[no-untyped-def]
            for marker, payload in mapping.items():
                if marker in url:
                    return payload
            raise AssertionError(f"unexpected teams URL: {url}")
        return fake_get_json

    def test_warm_downloads_only_missing_logos(self) -> None:
        self.write_logo("nba", "atl")
        payloads = {
            "/nba/teams": _teams_payload("nba", [("ATL", "Hawks"), ("BOS", "Celtics"), ("NY", "Knicks")]),
        }
        fetched: list[str] = []
        printed: list[str] = []

        def fake_fetch(url: str) -> bytes:
            fetched.append(url)
            return PNG_BYTES

        with patch.object(logo_cache, "_get_json", side_effect=self._teams_by_url(payloads)), \
             patch.object(logo_cache, "_fetch_logo_bytes", side_effect=fake_fetch), \
             patch("builtins.print", side_effect=lambda *args, **kwargs: printed.append(" ".join(str(a) for a in args))):
            stats = logo_cache.warm_logo_cache(("nba",))

        self.assertFalse(stats["skipped"])
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["existing"], 1)
        self.assertEqual(stats["downloaded"], 2)
        self.assertEqual(stats["failed"], 0)
        self.assertEqual(stats["ready"], 3)
        self.assertIn("https://a.espncdn.com/i/teamlogos/nba/500/bos.png", fetched)
        self.assertIn("https://a.espncdn.com/i/teamlogos/nba/500/ny.png", fetched)
        self.assertNotIn("https://a.espncdn.com/i/teamlogos/nba/500/atl.png", fetched)
        for path in (self.logo_path("nba", "atl"), self.logo_path("nba", "bos"), self.logo_path("nba", "ny")):
            self.assertTrue(path.is_file())
        warm_lines = [line for line in printed if line.startswith("[logo-cache] warmed")]
        self.assertEqual(len(warm_lines), 1)
        self.assertRegex(warm_lines[0], r"^\[logo-cache\] warmed 3/3 in \d+(\.\d+)?s \(\d+ new, 0 failed\)$")

    def test_warm_uses_logo_href_from_teams_payload(self) -> None:
        custom = "https://a.espncdn.com/i/teamlogos/nba/500-dark/atl.png"
        payloads = {"/nba/teams": _teams_payload("nba", [("ATL", "Hawks")], custom_href=custom)}
        fetched: list[str] = []
        with patch.object(logo_cache, "_get_json", side_effect=self._teams_by_url(payloads)), \
             patch.object(logo_cache, "_fetch_logo_bytes", side_effect=lambda url: fetched.append(url) or PNG_BYTES), \
             patch("builtins.print"):
            logo_cache.warm_logo_cache(("nba",))
        self.assertEqual(fetched, [custom])
        self.assertTrue(self.logo_path("nba", "atl").is_file())

    def test_warm_records_failures_and_continues(self) -> None:
        payloads = {
            "/nba/teams": _teams_payload("nba", [("ATL", "Hawks"), ("BOS", "Celtics")]),
        }

        def fake_fetch(url: str) -> bytes:
            if url.endswith("/bos.png"):
                raise logo_cache.LogoFetchError("boom")
            return PNG_BYTES

        with patch.object(logo_cache, "_get_json", side_effect=self._teams_by_url(payloads)), \
             patch.object(logo_cache, "_fetch_logo_bytes", side_effect=fake_fetch), \
             patch("builtins.print"):
            stats = logo_cache.warm_logo_cache(("nba",))
        self.assertEqual((stats["total"], stats["downloaded"], stats["failed"], stats["ready"]), (2, 1, 1, 1))
        self.assertTrue(self.logo_path("nba", "atl").is_file())
        self.assertFalse(self.logo_path("nba", "bos").exists())

    def test_warm_skips_sport_when_teams_list_fails(self) -> None:
        payloads = {"/nhl/teams": _teams_payload("nhl", [("TOR", "Maple Leafs")])}

        def fake_get_json(client, url, params=None):  # type: ignore[no-untyped-def]
            if "/nba/teams" in url:
                raise RuntimeError("nba teams down")
            return self._teams_by_url(payloads)(client, url, params)

        printed: list[str] = []
        with patch.object(logo_cache, "_get_json", side_effect=fake_get_json), \
             patch.object(logo_cache, "_fetch_logo_bytes", return_value=PNG_BYTES), \
             patch("builtins.print", side_effect=lambda *args, **kwargs: printed.append(" ".join(str(a) for a in args))):
            stats = logo_cache.warm_logo_cache(("nba", "nhl"))
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["downloaded"], 1)
        self.assertTrue(any("nba teams list failed" in line for line in printed))

    def test_warm_skips_when_lock_held_by_another_process(self) -> None:
        if logo_cache.fcntl is None:
            self.skipTest("fcntl unavailable")
        import fcntl

        root = logo_cache.cache_root()
        root.mkdir(parents=True, exist_ok=True)
        lock_path = root / logo_cache.WARM_LOCK_NAME
        handle = open(lock_path, "w")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(logo_cache, "_get_json", side_effect=AssertionError("must not discover")), \
                 patch("builtins.print"):
                stats = logo_cache.warm_logo_cache(("nba",))
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()
        self.assertTrue(stats["skipped"])
        self.assertEqual(stats["total"], 0)

    def test_start_warm_thread_is_daemon_and_runs_once(self) -> None:
        calls: list[object] = []
        release = threading.Event()
        original_thread = logo_cache._warm_thread
        logo_cache._warm_thread = None
        try:
            def fake_run(sports) -> None:  # type: ignore[no-untyped-def]
                calls.append(sports)
                release.wait(timeout=2)

            with patch.object(logo_cache, "_run_warm", side_effect=fake_run):
                thread = logo_cache.start_warm_thread()
                thread_again = logo_cache.start_warm_thread()
                self.assertIs(thread, thread_again)
                release.set()
                thread.join(timeout=2)
            self.assertTrue(thread.daemon)
            self.assertEqual(calls, [None])
        finally:
            release.set()
            logo_cache._warm_thread = original_thread


class ServerWarmGuardTests(unittest.TestCase):
    def test_warmer_is_disabled_while_running_unittests(self) -> None:
        # ``unittest`` is imported while this test runs, so importing server must
        # not kick off a background logo download in the test process.
        self.assertFalse(server._logo_warmer_enabled())

    def test_warmer_can_be_disabled_with_env(self) -> None:
        with patch.dict("os.environ", {"SPORTSBOARD_LOGO_WARM": "0"}):
            self.assertFalse(server._logo_warmer_enabled())

    def test_start_warmer_delegates_to_logo_cache(self) -> None:
        with patch.object(logo_cache, "start_warm_thread") as starter:
            server._start_logo_warmer()
        starter.assert_called_once()


if __name__ == "__main__":
    unittest.main()
