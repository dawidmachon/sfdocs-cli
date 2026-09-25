"""Shared HTTP client for all Salesforce doc sources.

Handles the three things every source needs:
  * browser TLS impersonation (Salesforce edges filter non-browser fingerprints),
  * a global politeness rate limiter (~8 req/s) shared across threads,
  * retries with cooldown + fingerprint rotation on 403/429.
"""
from __future__ import annotations

import json as _json
import random
import threading
import time
from dataclasses import dataclass

from curl_cffi import requests

IMPERSONATIONS = ["chrome", "chrome131", "edge101", "safari184"]


@dataclass
class FetchResult:
    ok: bool
    status: str                 # "ok" | "not_found" | "error:<detail>"
    text: str = ""
    json: object = None

    def __bool__(self) -> bool:  # convenient `if res:`
        return self.ok


class FetchClient:
    """Thread-safe GET client with pacing + retry. One instance per program."""

    def __init__(self, min_interval: float = 0.12, max_retries: int = 5,
                 cooldown_base: float = 8.0):
        self.min_interval = min_interval
        self.max_retries = max_retries
        self.cooldown_base = cooldown_base
        self._tls = threading.local()
        self._rate_lock = threading.Lock()
        self._last = [0.0]
        self.request_count = 0
        self._count_lock = threading.Lock()

    # -- internals ----------------------------------------------------------

    def _session(self) -> requests.Session:
        s = getattr(threading.current_thread(), "_sfdocs_session", None)
        if s is None:
            s = requests.Session(impersonate="chrome")
            threading.current_thread()._sfdocs_session = s
        return s

    def _pace(self):
        with self._rate_lock:
            wait = self._last[0] + self.min_interval - time.time()
            if wait > 0:
                time.sleep(wait)
            self._last[0] = time.time()
            with self._count_lock:
                self.request_count += 1

    # -- public ---------------------------------------------------------------

    def get(self, url: str, as_json: bool = False) -> FetchResult:
        last = "unknown"
        for attempt in range(self.max_retries):
            try:
                s = self._session()
                if attempt:  # rotate fingerprint on retries
                    s = requests.Session(
                        impersonate=IMPERSONATIONS[attempt % len(IMPERSONATIONS)])
                self._pace()
                r = s.get(url, timeout=120)
                if r.status_code == 200:
                    if as_json:
                        try:
                            return FetchResult(True, "ok", r.text, _json.loads(r.text))
                        except _json.JSONDecodeError:
                            last = "error:bad_json"
                            time.sleep(1 + attempt)
                            continue
                    return FetchResult(True, "ok", r.text)
                if r.status_code == 404:
                    return FetchResult(False, "not_found")
                if r.status_code in (403, 429):
                    cd = min(60, self.cooldown_base * (attempt + 1)) + random.uniform(0, 5)
                    time.sleep(cd)
                    last = f"error:http_{r.status_code}"
                    continue
                last = f"error:http_{r.status_code}"
                time.sleep(1 + attempt)
            except Exception as e:  # noqa: BLE001
                last = "error:" + repr(e)[:100]
                time.sleep(1 + attempt)
        return FetchResult(False, last)


_default_client: FetchClient | None = None
_client_lock = threading.Lock()


def default_client() -> FetchClient:
    global _default_client
    with _client_lock:
        if _default_client is None:
            _default_client = FetchClient()
        return _default_client


def set_default_client(client: FetchClient):
    global _default_client
    with _client_lock:
        _default_client = client
