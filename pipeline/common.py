"""Shared paths, constants and small helpers for the data pipeline."""

from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pycountry

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SITE_DIR = ROOT / "site"
SITE_DATA_DIR = SITE_DIR / "data"

FIGHTERS_PATH = DATA_DIR / "fighters.json"          # per-fighter gym research (cache)
GYMS_PATH = DATA_DIR / "gyms.json"                  # canonical gym registry
OVERRIDES_PATH = DATA_DIR / "overrides.json"        # manual corrections, always win
GEOCODE_CACHE_PATH = DATA_DIR / "geocode_cache.json"
TAPOLOGY_PATH = DATA_DIR / "tapology.json"            # fighter -> Tapology profile URL (from Wikipedia)
RANKINGS_PATH = DATA_DIR / "rankings" / "latest.json"
HISTORY_DIR = DATA_DIR / "rankings" / "history"
CHANGES_PATH = DATA_DIR / "rankings" / "changes.json"
ATLAS_PATH = SITE_DATA_DIR / "atlas.json"           # the single file the website loads

USER_AGENT = "ufc-gyms-map/2.0 (+https://github.com/Brettzim/ufc_gyms_map)"

# Display order and metadata for the 11 weight classes we map. The site reads all of it from
# atlas.json ("color" is the division's colour in the Fight Web), so this is the only list.
DIVISIONS: list[dict[str, str]] = [
    {"id": "heavyweight", "name": "Heavyweight", "short": "HW", "gender": "men", "color": "#ff4d3d"},
    {"id": "light-heavyweight", "name": "Light Heavyweight", "short": "LHW", "gender": "men", "color": "#ff8a3d"},
    {"id": "middleweight", "name": "Middleweight", "short": "MW", "gender": "men", "color": "#ffc94d"},
    {"id": "welterweight", "name": "Welterweight", "short": "WW", "gender": "men", "color": "#a3e35b"},
    {"id": "lightweight", "name": "Lightweight", "short": "LW", "gender": "men", "color": "#3fdcae"},
    {"id": "featherweight", "name": "Featherweight", "short": "FW", "gender": "men", "color": "#38c6ff"},
    {"id": "bantamweight", "name": "Bantamweight", "short": "BW", "gender": "men", "color": "#5d8bff"},
    {"id": "flyweight", "name": "Flyweight", "short": "FLW", "gender": "men", "color": "#a36bff"},
    {"id": "womens-bantamweight", "name": "Women's Bantamweight", "short": "WBW", "gender": "women", "color": "#ff5f9e"},
    {"id": "womens-flyweight", "name": "Women's Flyweight", "short": "WFLW", "gender": "women", "color": "#e46cff"},
    {"id": "womens-strawweight", "name": "Women's Strawweight", "short": "WSW", "gender": "women", "color": "#ff9ecf"},
]
DIVISION_IDS = {d["id"] for d in DIVISIONS}
P4P_IDS = {"mens-p4p": "Men's Pound-for-Pound", "womens-p4p": "Women's Pound-for-Pound"}


def slugify(text: str) -> str:
    """ASCII, lowercase, hyphenated slug. 'Lone’er Kavanagh' -> 'loneer-kavanagh'."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("’", "").replace("'", "").replace("`", "")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text


def division_id(name: str) -> str | None:
    """Map a heading such as "Women's Strawweight" or "Men's pound-for-pound" to an id."""
    s = slugify(name)
    s = s.replace("women-s-", "womens-").replace("men-s-", "mens-")
    if "pound-for-pound" in s:
        return "womens-p4p" if s.startswith("womens") else "mens-p4p"
    return s if s in DIVISION_IDS else None


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path: Path, data: Any, *, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        else:
            json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
    os.replace(tmp, path)


# ── countries ────────────────────────────────────────────────────────────────

# Names that Wikipedia / the model use but pycountry does not resolve the way we want.
_COUNTRY_ALIASES = {
    "usa": "US", "us": "US", "united states": "US", "united states of america": "US",
    "america": "US", "american": "US", "puerto rico": "US",
    "uk": "GB", "united kingdom": "GB", "great britain": "GB", "england": "GB",
    "scotland": "GB", "wales": "GB", "northern ireland": "GB", "britain": "GB",
    "republic of ireland": "IE", "ireland": "IE",
    "georgia (country)": "GE", "georgia": "GE",
    "russia": "RU", "russian federation": "RU",
    "south korea": "KR", "korea": "KR", "north korea": "KP",
    "czech republic": "CZ", "czechia": "CZ",
    "turkey": "TR", "türkiye": "TR", "turkiye": "TR",
    "moldova": "MD", "kosovo": "XK", "bosnia": "BA", "bosnia and herzegovina": "BA",
    "iran": "IR", "venezuela": "VE", "bolivia": "BO", "taiwan": "TW", "vietnam": "VN",
    "uae": "AE", "united arab emirates": "AE", "dubai": "AE", "holland": "NL",
    "trinidad": "TT", "trinidad and tobago": "TT", "dr congo": "CD",
    "democratic republic of the congo": "CD", "dagestan": "RU", "chechnya": "RU",
    "kyrgyzstan": "KG", "laos": "LA", "syria": "SY", "tanzania": "TZ",
}

# ISO 3166-1 numeric codes for codes pycountry does not carry.
_EXTRA_NUMERIC = {"XK": "-99"}
_EXTRA_NAMES = {"XK": "Kosovo"}

# Short display names (pycountry's official ones are long, e.g. "Russian Federation").
_DISPLAY_NAMES = {
    "US": "United States", "GB": "United Kingdom", "RU": "Russia", "KR": "South Korea",
    "IR": "Iran", "VE": "Venezuela", "BO": "Bolivia", "MD": "Moldova", "CZ": "Czechia",
    "TR": "Türkiye", "TW": "Taiwan", "VN": "Vietnam", "SY": "Syria", "TZ": "Tanzania",
    "LA": "Laos", "CD": "DR Congo", "KP": "North Korea", "BA": "Bosnia and Herzegovina",
}


def country_code(name: str | None) -> str | None:
    """Resolve a free-text country / nationality to an ISO alpha-2 code, or None."""
    if not name:
        return None
    key = name.strip().lower()
    if key in _COUNTRY_ALIASES:
        return _COUNTRY_ALIASES[key]
    if len(key) == 2:
        c = pycountry.countries.get(alpha_2=key.upper())
        if c:
            return c.alpha_2
    if len(key) == 3:
        c = pycountry.countries.get(alpha_3=key.upper())
        if c:
            return c.alpha_2
    try:
        return pycountry.countries.lookup(name.strip()).alpha_2
    except LookupError:
        pass
    try:
        return pycountry.countries.search_fuzzy(name.strip())[0].alpha_2
    except LookupError:
        return None


def country_name(code: str | None) -> str | None:
    if not code:
        return None
    if code in _DISPLAY_NAMES:
        return _DISPLAY_NAMES[code]
    if code in _EXTRA_NAMES:
        return _EXTRA_NAMES[code]
    c = pycountry.countries.get(alpha_2=code)
    return getattr(c, "common_name", None) or (c.name if c else None)


def country_numeric(code: str | None) -> str | None:
    """ISO numeric id, matching the `id` of features in the world-atlas TopoJSON."""
    if not code:
        return None
    if code in _EXTRA_NUMERIC:
        return _EXTRA_NUMERIC[code]
    c = pycountry.countries.get(alpha_2=code)
    return c.numeric if c else None
