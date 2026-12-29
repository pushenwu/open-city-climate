"""HTTP fetch layer: caching, retries, rate limiting, provenance manifest.

Every response that lands on disk is recorded in ``data/raw/manifest.json``
with the exact URL, params, timestamp and SHA-256 of the payload, so any
published row can be traced back to the request that produced it.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

USER_AGENT = "open-city-climate/0.1 (open data pipeline; non-commercial)"


class FetchError(RuntimeError):
    """Raised when a request cannot be satisfied after retries."""


class FatalFetchError(FetchError):
    """Raised for non-retryable client errors (4xx other than 429).

    The message carries the server's explanation so callers can react to it,
    e.g. splitting a batch that exceeded the API's data-volume ceiling.
    """

    def __init__(self, message: str, *, status: int, body: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.body = body


class RateLimitError(FetchError):
    """Raised when the API quota is exhausted and the reset is too far away.

    Open-Meteo meters usage by *data volume*, not by request count: the
    ``X-RateLimit-Limit`` header reports a weighted hourly budget (5000 units
    observed) and a single multi-year, multi-variable, multi-city request can
    consume a large share of it. Waiting an hour inside a build is worse than
    failing clearly, so long resets abort instead of sleeping.
    """

    def __init__(self, message: str, *, retry_after: float, remaining: float | None) -> None:
        super().__init__(message)
        self.retry_after = retry_after
        self.remaining = remaining


@dataclass
class ManifestEntry:
    url: str
    params: dict[str, Any]
    path: str
    fetched_at: str
    sha256: str
    bytes: int
    status: int


class Fetcher:
    """Caching HTTP client with polite rate limiting.

    Parameters
    ----------
    raw_dir:
        Directory that stores raw payloads. Files are named by a hash of
        (url, params) so repeated runs reuse the same payload.
    min_interval:
        Seconds to wait between *network* requests. Cached hits are free.
    retries:
        Attempts per request before giving up.
    force:
        Ignore the cache and refetch everything.
    """

    def __init__(
        self,
        raw_dir: Path,
        *,
        min_interval: float = 3.0,
        retries: int = 4,
        timeout: float = 90.0,
        force: bool = False,
        max_rate_limit_wait: float = 120.0,
    ) -> None:
        self.raw_dir = raw_dir
        self.min_interval = min_interval
        self.retries = retries
        self.timeout = timeout
        self.force = force
        self.max_rate_limit_wait = max_rate_limit_wait
        self._last_request = 0.0
        self._session = requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT
        self.entries: list[ManifestEntry] = []
        self.cache_hits = 0
        self.network_calls = 0
        self.quota_remaining: float | None = None
        self.quota_limit: float | None = None

    # -- internals ---------------------------------------------------------

    def _cache_key(self, url: str, params: dict[str, Any]) -> str:
        blob = url + "?" + json.dumps(params, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:20]

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self._last_request = time.monotonic()

    def _load_manifest(self) -> list[ManifestEntry]:
        mf = self.raw_dir / "manifest.json"
        if not mf.exists():
            return []
        try:
            with mf.open(encoding="utf-8") as fh:
                return [ManifestEntry(**e) for e in json.load(fh)]
        except (json.JSONDecodeError, TypeError, KeyError):
            # A corrupt manifest must not break the pipeline; it is rebuilt.
            return []

    def _save_manifest(self) -> None:
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        mf = self.raw_dir / "manifest.json"
        merged = {e.path: e for e in self._load_manifest()}
        for e in self.entries:
            merged[e.path] = e
        with mf.open("w", encoding="utf-8") as fh:
            json.dump(
                [asdict(e) for e in sorted(merged.values(), key=lambda x: x.path)],
                fh,
                ensure_ascii=False,
                indent=2,
            )

    # -- public API --------------------------------------------------------

    def get_json(
        self,
        url: str,
        params: dict[str, Any],
        *,
        subdir: str,
    ) -> Any:
        """Return parsed JSON for ``url``/``params``, using the disk cache."""
        target_dir = self.raw_dir / subdir
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / f"{self._cache_key(url, params)}.json"

        if path.exists() and not self.force:
            with path.open(encoding="utf-8") as fh:
                payload = json.load(fh)
            self.cache_hits += 1
            self.entries.append(
                ManifestEntry(
                    url=url,
                    params=params,
                    path=str(path.relative_to(self.raw_dir)).replace("\\", "/"),
                    fetched_at=datetime.fromtimestamp(
                        path.stat().st_mtime, tz=timezone.utc
                    ).isoformat(),
                    sha256=_sha256_file(path),
                    bytes=path.stat().st_size,
                    status=200,
                )
            )
            return payload

        last_err: Exception | None = None
        for attempt in range(1, self.retries + 1):
            self._throttle()
            try:
                resp = self._session.get(url, params=params, timeout=self.timeout)
                self.network_calls += 1

                if resp.status_code == 429:
                    retry_after = float(resp.headers.get("Retry-After") or 60.0)
                    remaining = _hdr_float(resp, "X-RateLimit-Remaining")
                    if retry_after > self.max_rate_limit_wait:
                        raise RateLimitError(
                            f"API quota exhausted; resets in {retry_after / 60:.0f} min. "
                            f"Re-run later (the raw cache means no work is lost).",
                            retry_after=retry_after,
                            remaining=remaining,
                        )
                    raise FetchError(f"HTTP 429 rate limited, waiting {retry_after:.0f}s")

                if 400 <= resp.status_code < 500:
                    # Client error: retrying will not help. Surface the body so the
                    # caller can adapt (e.g. split an oversized batch).
                    raise FatalFetchError(
                        f"HTTP {resp.status_code} for {url}: {resp.text[:300]}",
                        status=resp.status_code,
                        body=resp.text[:2000],
                    )

                if resp.status_code >= 500:
                    raise FetchError(f"HTTP {resp.status_code}")

                resp.raise_for_status()
                self.quota_remaining = _hdr_float(resp, "X-RateLimit-Remaining")
                self.quota_limit = _hdr_float(resp, "X-RateLimit-Limit")
                payload = resp.json()
                break
            except (FatalFetchError, RateLimitError):
                raise
            except (requests.RequestException, FetchError, ValueError) as exc:
                last_err = exc
                if attempt == self.retries:
                    raise FetchError(
                        f"failed after {self.retries} attempts: {url} :: {exc}"
                    ) from exc
                # Exponential backoff: 2s, 4s, 8s ...
                time.sleep(2**attempt)
        else:  # pragma: no cover - loop always breaks or raises
            raise FetchError(f"failed: {url} :: {last_err}")

        with path.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)

        self.entries.append(
            ManifestEntry(
                url=url,
                params=params,
                path=str(path.relative_to(self.raw_dir)).replace("\\", "/"),
                fetched_at=datetime.now(timezone.utc).isoformat(),
                sha256=_sha256_file(path),
                bytes=path.stat().st_size,
                status=200,
            )
        )
        return payload

    def close(self) -> None:
        self._save_manifest()
        self._session.close()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _hdr_float(resp: requests.Response, name: str) -> float | None:
    raw = resp.headers.get(name)
    if raw is None:
        return None
    try:
        return float(raw)
    except ValueError:
        return None
