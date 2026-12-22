"""Street addresses and exact map positions for gyms.

The research step places most gyms at their city's centre. This step finds the building:
1. OpenStreetMap (Nominatim, free): the gym itself, if it is mapped there.
2. A street address already known (from research or a manual fix): Nominatim turns it into a
   position. Either way the position must be within 40 km of the gym's city, or it is not used.
Misses are retried after RECHECK_DAYS, and so is placing a known address the geocoder could not
read. Found addresses are kept; a gym with precision "exact" is never moved back to a city centre by
later research. "postcode" means the pin is at the centre of the address's postcode area.
"""

from __future__ import annotations

import re
import time
import unicodedata

import requests

from .common import USER_AGENT, today
from .geo import NOMINATIM_URL, haversine_km

RECHECK_DAYS = 90
NOT_A_GYM = {"amenity": {"cafe", "restaurant", "bar", "pub", "fast_food", "parking", "school", "university"},
             "tourism": None, "shop": None, "highway": None, "place": None, "boundary": None}
MAX_KM = 40
GENERIC = set(
    "mma gym team academy fight fighting club bjj jiu jitsu brazilian martial arts art training center centre "
    "fitness kickboxing boxing muay thai wrestling the and de do da of combat sports sport performance elite pro "
    "school dojo factory lab hq".split()
)


def _tokens(s: str) -> list[str]:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return [t for t in re.split(r"[^a-z0-9]+", s) if t]


def _age_days(iso: str | None) -> int:
    from datetime import date
    try:
        return (date.today() - date.fromisoformat(iso[:10])).days if iso else 10_000
    except ValueError:
        return 10_000


def format_address(a: dict) -> str:
    """A compact postal address from Nominatim's addressdetails."""
    cc = a.get("country_code")
    english = cc in ("us", "ca", "au", "gb", "nz", "ie")
    street = " ".join(x for x in (a.get("house_number"), a.get("road")) if x)
    if not english and a.get("house_number") and a.get("road"):
        street = f"{a['road']} {a['house_number']}"           # "Rua Augusta 123"
    place = a.get("city") or a.get("town") or a.get("village") or a.get("suburb") or a.get("municipality")
    if cc in ("us", "ca", "au"):                              # "San Jose, CA 95125"
        region = " ".join(x for x in ((a.get("ISO3166-2-lvl4") or "").split("-")[-1] or a.get("state"), a.get("postcode")) if x)
        parts = [street, place, region]
    elif english:                                             # "Colchester CO2 8JZ"
        parts = [street, " ".join(x for x in (place, a.get("postcode")) if x)]
    else:                                                     # "80430-040 Curitiba"
        parts = [street, " ".join(x for x in (a.get("postcode"), place) if x), a.get("state") if not place else None]
    return ", ".join(p for p in parts if p)


class Nominatim:
    """One request per second (Nominatim's usage policy), identified by our User-Agent."""

    def __init__(self, get=requests.get, pause: float = 1.1):
        self.get, self.pause, self._last = get, pause, 0.0

    def search(self, **params) -> list[dict]:
        wait = self.pause - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        r = self.get(NOMINATIM_URL, params={"format": "jsonv2", "addressdetails": 1, "limit": 5, "accept-language": "en", **params},
                     headers={"User-Agent": USER_AGENT}, timeout=20)
        r.raise_for_status()
        return r.json()


def osm_lookup(g: dict, nom: Nominatim) -> dict | None:
    """The gym as mapped in OpenStreetMap, if its name matches and it is in the right city."""
    core = re.sub(r"\s*\(.*?\)", "", g["name"]).strip()
    names = list(dict.fromkeys([core, *re.findall(r"\((.*?)\)", g["name"])]))
    want = {t for t in _tokens(g["name"]) if t not in GENERIC}
    for q in names:
        for res in nom.search(q=f"{q}, {g['city']}", countrycodes=(g.get("cc") or "").lower()):
            bad = NOT_A_GYM.get(res.get("category"), set())
            if bad is None or res.get("type") in bad:
                continue                                     # a café or street of the same name, not the gym
            have = set(_tokens(res.get("name") or res.get("display_name", "").split(",")[0]))
            near = haversine_km(g["lat"], g["lon"], float(res["lat"]), float(res["lon"])) <= MAX_KM
            if near and (want & have if want else set(_tokens(core)) <= have):
                addr = format_address(res.get("address") or {})
                if addr:
                    return {"lat": round(float(res["lat"]), 5), "lon": round(float(res["lon"]), 5), "address": addr,
                            "source": f"https://www.openstreetmap.org/{res.get('osm_type')}/{res.get('osm_id')}"}
    return None


UNIT = re.compile(r"^(?:ste|suite|unit|units|bldg|building|shop|apt|floor|rear|#)\b\.?\s*[\w/-]*\s*", re.I)
UNIT_TAIL = re.compile(r"\s+(?:ste|suite|unit|bldg|#)\.?\s*[\w/-]+$", re.I)
POSTCODE = re.compile(r"\b(\d{5}-\d{3}|\d{5}(?:-\d{4})?|\d{3}\s?\d{2}|[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}|[A-Z]\d[A-Z]\s?\d[A-Z]\d|\d{4})\b")


def _is_country(seg: str, cc: str) -> bool:
    import pycountry
    from .common import _COUNTRY_ALIASES, country_name
    seg = seg.strip().lower()
    c = pycountry.countries.get(alpha_2=cc) if cc else None
    names = {country_name(cc) or "", *(getattr(c, a, "") for a in ("name", "common_name", "official_name"))}
    return bool(cc) and (seg in {n.lower() for n in names if n} or _COUNTRY_ALIASES.get(seg) == cc)


def clean_address(address: str, g: dict) -> str:
    """The address as shown on the site: without a trailing country (the card already names it)."""
    parts = [p.strip() for p in address.split(",") if p.strip()]
    while len(parts) > 1 and _is_country(parts[-1], g.get("cc") or ""):
        parts.pop()
    return ", ".join(parts)


def geocode_queries(address: str, g: dict) -> list[tuple[dict, str]]:
    """Nominatim queries for an address, most precise first, each with the precision it gives.

    Free-text search fails on suite/unit numbers and some local formats, so retry without them,
    then as a structured street + city query, then fall back to the postcode's area."""
    cc = g.get("cc") or ""
    parts = [p.strip() for p in clean_address(address, g).split(",") if p.strip()]
    bare = [UNIT_TAIL.sub("", UNIT.sub("", p)).strip() for p in parts]
    bare = [p for p in bare if p and not re.fullmatch(r"(?:ste|suite|unit|#)?\s*[\w-]{1,4}", p, re.I)]
    queries = [({"q": ", ".join(parts)}, "exact"), ({"q": ", ".join(bare)}, "exact")]
    street = next((p for p in bare if re.search(r"\d", p) and re.search(r"[^\W\d]{3}", p)
                   and not POSTCODE.fullmatch(p)), None)
    if street:
        street = re.sub(r"\s*[–-]\s*\d.*$", "", street)          # "Rua do Paraíso 67 – 3º andar"
        queries.append(({"street": street, "city": g["city"]}, "exact"))
    codes = POSTCODE.findall(", ".join(parts[1:]) or parts[0])
    if codes:
        queries.append(({"postalcode": codes[-1]}, "postcode"))
    seen, out = set(), []
    for params, precision in queries:
        key = tuple(sorted(params.items()))
        if key not in seen:
            seen.add(key)
            out.append(({**params, "countrycodes": cc.lower()}, precision))
    return out


def geocode_address(address: str, g: dict, nom: Nominatim) -> tuple[float, float, str] | None:
    """(lat, lon, precision) for an address, within MAX_KM of the gym's city, or None."""
    for params, precision in geocode_queries(address, g):
        for res in nom.search(**params):
            lat, lon = float(res["lat"]), float(res["lon"])
            if haversine_km(g["lat"], g["lon"], lat, lon) <= MAX_KM:
                return round(lat, 5), round(lon, 5), precision
    return None


def update_addresses(gyms: dict, wanted: set[str], nom: Nominatim, log=print) -> int:
    """Fill in addresses for the gyms in `wanted` from OpenStreetMap. Returns how many were found."""
    found = 0
    for gid in sorted(wanted):
        g = gyms.get(gid)
        if not g:
            continue
        if g.get("address"):
            # Known address but no pin yet (the geocoder couldn't read it): try again, free.
            if g.get("precision") != "exact" and _age_days(g.get("geo_checked")) >= RECHECK_DAYS:
                try:
                    g["address"] = clean_address(g["address"], g)
                    pos = geocode_address(g["address"], g, nom)
                    g["geo_checked"] = today()
                except Exception as exc:
                    log(f"    address: {g['name']}: {exc}")
                    continue
                if pos:
                    g.update(lat=pos[0], lon=pos[1], precision=pos[2])
                    log(f"    pinned: {g['name']}: {g['address']} ({pos[2]})")
            continue
        if _age_days(g.get("osm_checked")) < RECHECK_DAYS:
            continue
        try:
            hit = osm_lookup(g, nom)
            g["osm_checked"] = today()
        except Exception as exc:  # one gym's failure shouldn't stop the update; it is retried next run
            log(f"    address: {g['name']}: {exc}")
            continue
        if hit:
            found += 1
            g["address"] = hit["address"]
            g["address_source"] = hit.get("source")
            if "lat" in hit:
                g.update(lat=hit["lat"], lon=hit["lon"], precision=hit.get("precision", "exact"))
            log(f"    address: {g['name']}: {hit['address']}" + ("" if "lat" in hit else " (position not found)"))
    return found
