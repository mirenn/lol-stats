from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from .config import RANKED_SOLO_QUEUE, RANKED_SOLO_QUEUE_ID
from .rate_limiter import SlidingWindowRateLimiter

logger = logging.getLogger(__name__)


class RiotAPIError(RuntimeError):
    """Raised when the Riot API returns an unrecoverable error."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(f"Riot API error {status_code}: {message}")
        self.status_code = status_code


class RiotClient:
    """Thin HTTP client for Riot Games API with sliding-window throttling and retries."""

    def __init__(
        self,
        api_key: str,
        *,
        platform_region: str = "jp1",
        regional_routing: str = "asia",
        rate_limiter: SlidingWindowRateLimiter | None = None,
        timeout: float = 15.0,
        max_retries: int = 4,
    ) -> None:
        if not api_key:
            raise ValueError("RIOT_API_KEY is required to call the Riot API.")
        self._platform_base = f"https://{platform_region}.api.riotgames.com"
        self._regional_base = f"https://{regional_routing}.api.riotgames.com"
        self._limiter = rate_limiter or SlidingWindowRateLimiter([(18, 1.0), (95, 120.0)])
        self._max_retries = max_retries
        self._client = httpx.Client(
            headers={"X-Riot-Token": api_key},
            timeout=timeout,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> RiotClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _get_json(self, url: str, params: dict[str, Any] | None = None) -> Any | None:
        for attempt in range(1, self._max_retries + 1):
            self._limiter.acquire()
            try:
                resp = self._client.get(url, params=params)
            except httpx.RequestError as exc:
                if attempt >= self._max_retries:
                    raise RiotAPIError(0, str(exc)) from exc
                time.sleep(min(2.0**attempt, 10.0))
                continue

            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 404:
                return None
            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After", "5"))
                logger.warning("Hit 429 rate limit on %s; sleeping %ss", url, retry_after)
                self._limiter.on_rate_limited(retry_after)
                continue
            if resp.status_code in (401, 403):
                raise RiotAPIError(
                    resp.status_code,
                    "Authentication failed (check if Development RIOT_API_KEY expired).",
                )
            if 500 <= resp.status_code < 600:
                if attempt >= self._max_retries:
                    raise RiotAPIError(resp.status_code, resp.text)
                time.sleep(min(2.0**attempt, 10.0))
                continue

            raise RiotAPIError(resp.status_code, resp.text)

        raise RiotAPIError(0, f"Exceeded max retries for {url}")

    def get_apex_league(self, tier: str) -> list[dict[str, Any]]:
        """Fetch Challenger / Grandmaster / Master entries."""
        endpoint_map = {
            "CHALLENGER": "challengerleagues",
            "GRANDMASTER": "grandmasterleagues",
            "MASTER": "masterleagues",
        }
        resource = endpoint_map[tier.upper()]
        url = f"{self._platform_base}/lol/league/v4/{resource}/by-queue/{RANKED_SOLO_QUEUE}"
        data = self._get_json(url)
        if not data:
            return []
        return list(data.get("entries", []))

    def get_division_entries(self, tier: str, division: str, page: int = 1) -> list[dict[str, Any]]:
        """Fetch Diamond / Emerald league entries for a specific division and page."""
        url = f"{self._platform_base}/lol/league/v4/entries/{RANKED_SOLO_QUEUE}/{tier.upper()}/{division.upper()}"
        data = self._get_json(url, params={"page": page})
        return list(data or [])

    def get_match_ids(
        self,
        puuid: str,
        *,
        count: int = 20,
        start_time: int | None = None,
    ) -> list[str]:
        """Fetch ranked solo match IDs for a player PUUID."""
        url = f"{self._regional_base}/lol/match/v5/matches/by-puuid/{puuid}/ids"
        params: dict[str, Any] = {
            "queue": RANKED_SOLO_QUEUE_ID,
            "type": "ranked",
            "count": count,
        }
        if start_time and start_time > 0:
            params["startTime"] = int(start_time)
        data = self._get_json(url, params=params)
        return list(data or [])

    def get_match(self, match_id: str) -> dict[str, Any] | None:
        """Fetch full match detail JSON (no timeline)."""
        url = f"{self._regional_base}/lol/match/v5/matches/{match_id}"
        return self._get_json(url)
