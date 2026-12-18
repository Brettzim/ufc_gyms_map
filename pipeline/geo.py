"""Geocoding via OpenStreetMap Nominatim (free, no key), cached in data/geocode_cache.json.

Used to *verify* the coordinates the AI returns: a gym must sit inside or near
the city it is said to be in. Nominatim's usage policy allows ≤1 request/second
with an identifying User-Agent; the cache keeps repeat runs to near zero calls.
"""

from __future__ import annotations

import math
from datetime import date
import time

import requests

from .common import GEOCODE_CACHE_PATH, USER_AGENT, read_json, write_json

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


MISS_DAYS = 30   # how long an empty geocoder answer is trusted before asking again


def _days_since(day: str | None) -> int:
    try:
        return (date.today() - date.fromisoformat(day)).days
    except (TypeError, ValueError):
        return MISS_DAYS   # an old-style empty entry (null) or a bad date: ask again


class Geocoder:
    def __init__(self, offline: bool = False):
        self.cache: dict[str, list | dict | None] = read_json(GEOCODE_CACHE_PATH, {})
        self.offline = offline
        self._last = 0.0
        self.dirty = False

    def lookup(self, query: str) -> tuple[float, float] | None:
        key = query.strip().lower()
        hit = self.cache.get(key)
        if isinstance(hit, list):
            return (hit[0], hit[1])
        if isinstance(hit, dict) and _days_since(hit.get("miss")) < MISS_DAYS:
            return None   # Nominatim found nothing recently: don't ask again yet
        if self.offline:
            return None
        wait = 1.1 - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        try:
            r = requests.get(
                NOMINATIM_URL,
                params={"q": query, "format": "json", "limit": 1},
                headers={"User-Agent": USER_AGENT},
                timeout=20,
            )
            r.raise_for_status()
            data = r.json()
        except (requests.RequestException, ValueError):
            return None  # transient failure: don't cache
        if not data:
            # Remember the empty answer with its date, so it's asked again after MISS_DAYS
            # (a misspelling fixed upstream, or a Nominatim hiccup, doesn't stay unresolvable).
            self.cache[key] = {"miss": date.today().isoformat()}
            self.dirty = True
            return None
        result = [round(float(data[0]["lat"]), 5), round(float(data[0]["lon"]), 5)]
        self.cache[key] = result
        self.dirty = True
        return (result[0], result[1])

    def city(self, city: str, region: str | None, country: str) -> tuple[float, float] | None:
        parts = [p for p in (city, region, country) if p]
        hit = self.lookup(", ".join(parts))
        if hit is None and region:
            hit = self.lookup(f"{city}, {country}")
        return hit

    def save(self) -> None:
        if self.dirty:
            write_json(GEOCODE_CACHE_PATH, self.cache)
            self.dirty = False
