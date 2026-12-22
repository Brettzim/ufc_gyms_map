"""Checking and storing gym research findings.

The research itself is done by a Claude Code session on the owner's subscription, following
gym-research.md (no API calls). The session writes one row per fighter to the month's
research/fighter_gyms_YYYYMM.csv (pipeline/gym_csv.py reads it); `apply_finding` then checks each
finding before trusting it:

* every source URL must be one the session says it saw (sources without a URL are dropped);
* the gym coordinates must fall within ~40 km of the city it names, checked
  against OpenStreetMap; otherwise the city's coordinates are used instead;
* gyms are matched to a canonical registry so "AKA" and "American Kickboxing
  Academy" end up as one pin.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .common import country_code, country_name, slugify, today
from .geo import Geocoder, haversine_km

CITY_TOLERANCE_KM = 40
MODEL_LABEL = "claude-code-session"   # stored as the record's "model"

# The shape of one finding (gym-research.md explains each field).
_STR = {"type": "string"}
ANSWER_SCHEMA: dict[str, Any] = {
    "required": [
        "status", "gym_name", "known_gym_id", "address", "city", "region", "country",
        "latitude", "longitude", "coordinate_precision", "also_trains_at",
        "confidence", "as_of", "evidence", "sources", "previous_gym_status", "tapology_url",
    ],
    "properties": {
        "status": {"type": "string", "enum": ["found", "not_found"]},
        "gym_name": _STR, "known_gym_id": _STR, "address": _STR, "city": _STR, "region": _STR, "country": _STR,
        "latitude": {"type": "number"}, "longitude": {"type": "number"},
        "coordinate_precision": {"type": "string", "enum": ["exact", "approximate", "city"]},
        "also_trains_at": {"type": "array"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "as_of": _STR, "evidence": _STR, "sources": {"type": "array"},
        "previous_gym_status": {"type": "string", "enum": ["no_previous", "still_current", "left", "unclear"]},
        "tapology_url": _STR,
    },
}


# The longest text a finding may put on the site, per field. Real rows are far shorter
# (evidence is one or two sentences); a longer cell is a mistake or text planted on a web page.
MAX_LEN = {"gym_name": 80, "city": 60, "region": 60, "country": 60, "address": 160,
           "evidence": 600, "tapology_url": 300}
MAX_ITEM = {"also_trains_at": 80, "source title": 160, "source url": 500}


def check(d: dict) -> list[str]:
    """What is wrong with one finding (empty if nothing)."""
    problems = [f"missing {k}" for k in ANSWER_SCHEMA["required"] if k not in d]
    for k, spec in ANSWER_SCHEMA["properties"].items():
        if k in d and "enum" in spec and d[k] not in spec["enum"]:
            problems.append(f"{k} must be one of {spec['enum']}")
    if d.get("status") == "found" and not (d.get("gym_name") and d.get("city") and d.get("country")):
        problems.append("a found gym needs gym_name, city and country")
    for k, limit in MAX_LEN.items():
        if len(str(d.get(k) or "")) > limit:
            problems.append(f"{k} is longer than {limit} characters")
    if any(len(str(x)) > MAX_ITEM["also_trains_at"] for x in d.get("also_trains_at") or []):
        problems.append(f"an also_trains_at entry is longer than {MAX_ITEM['also_trains_at']} characters")
    for s in d.get("sources") or []:
        s = s if isinstance(s, dict) else {}
        if len(str(s.get("title") or "")) > MAX_ITEM["source title"]:
            problems.append(f"a source title is longer than {MAX_ITEM['source title']} characters")
        if len(str(s.get("url") or "")) > MAX_ITEM["source url"]:
            problems.append(f"a source url is longer than {MAX_ITEM['source url']} characters")
    return problems


# Fighter profile pages that list a team: often unchanged for years after a move (gym-research.md).
_LISTING = re.compile(
    r"^([a-z]{2}\.)?(ufc\.com|ufcespanol\.com|[a-z.]*ufc\.[a-z.]+)/(index%2ephp/)?athlete/"
    r"|^sherdog\.com/fighter/|^tapology\.com/fightcenter/fighters/"
    r"|^([a-z]+\.)?espn(deportes)?\.[a-z.]+/mma/(fighter|peleador|lutador)"
    r"|^([a-z]+\.)?wikipedia\.(org|com)/wiki/"
)


def only_listings(sources: list[dict]) -> bool:
    """True if every source is a fighter profile listing (UFC.com, Sherdog, Tapology, ESPN, Wikipedia)."""
    return bool(sources) and all(_LISTING.search(_norm_url(s.get("url", ""))) for s in sources)


@dataclass
class Finding:
    fighter_id: str
    name: str
    data: dict[str, Any]
    seen_urls: set[str] = field(default_factory=set)


# ══════════════════════════════════════════════════════════════════════════════
# The research brief
# ══════════════════════════════════════════════════════════════════════════════

def known_gyms_block(gyms: dict[str, dict], overrides: dict | None = None) -> str:
    """The gym list a finding picks known_gym_id from, with the owner's manual gym fixes applied."""
    patches = {k: v for k, v in ((overrides or {}).get("gyms") or {}).items() if not k.startswith("_")}
    gyms = {gid: {**gyms.get(gid, {}), **patches.get(gid, {})} for gid in {*gyms, *patches}}
    lines = [f"{gid} | {g['name']} | {g['city']}, {g.get('country', '')}" for gid, g in sorted(gyms.items())]
    return "Known gyms (id | name | location):\n" + ("\n".join(lines) if lines else "(none yet)")


def fighter_prompt(f: dict) -> str:
    lines = [f"Fighter: {f['name']}"]
    lines.append("Ranked: " + "; ".join(f["ranked_as"]))
    if f.get("nationality"):
        lines.append(f"Nationality: {f['nationality']}")
    if f.get("wiki"):
        lines.append(f"Wikipedia: {f['wiki']}")
    if f.get("previous_gym"):
        lines.append(
            f"Previously recorded gym: {f['previous_gym']} (recorded {f.get('previous_date') or 'unknown date'}). "
            "Check whether this is still current."
        )
    lines.append(f"Today's date: {today()}")
    lines.append("\nFind this fighter's current primary training gym.")
    return "\n".join(lines)


def _norm_url(u: str) -> str:
    u = u.strip()
    u = re.sub(r"^https?://(www\.)?", "", u, flags=re.I)
    u = u.split("#")[0].rstrip("/")
    return u.lower()


# ══════════════════════════════════════════════════════════════════════════════
# Verifying and storing a finding
# ══════════════════════════════════════════════════════════════════════════════

def _initials(name: str, *, keep_filler: bool = False) -> str:
    filler = {"the", "of", "and"} if keep_filler else {"the", "of", "and", "mma", "gym", "team"}
    words = [w for w in re.split(r"[^A-Za-z0-9]+", name) if w and w.lower() not in filler]
    return "".join(w[0] for w in words).lower()


def _core_name(name: str) -> str:
    """Strip filler and parenthetical acronyms: 'AKA (American Kickboxing Academy)' -> 'aka'."""
    name = re.sub(r"\(.*?\)", "", name)
    words = [w for w in slugify(name).split("-") if w not in {"the", "mma", "gym", "team", "fight", "club"}]
    return "-".join(words)


def match_existing_gym(name: str, city: str, cc: str | None, gyms: dict[str, dict]) -> str | None:
    """Find a registry gym in the same city that is clearly the same gym."""
    city_slug = slugify(city)
    names = _name_keys(name)
    for gid, g in gyms.items():
        if slugify(g.get("city", "")) != city_slug or (cc and g.get("cc") and g["cc"] != cc):
            continue
        cand = _name_keys(g["name"]).union(*(_name_keys(a) for a in g.get("aliases", [])))
        if names & cand:
            return gid
        if any(len(a) > 3 and len(b) > 3 and (a in b or b in a) for a in names for b in cand):
            return gid
    return None


def _name_keys(name: str) -> set[str]:
    """Comparable keys for a gym name: core words, initials, and any (parenthetical)."""
    keys = {_core_name(name)}
    keys |= {i for i in (_initials(name), _initials(name, keep_filler=True)) if len(i) >= 2}
    paren = re.search(r"\((.*?)\)", name)
    if paren:
        keys.add(_core_name(paren.group(1)))
        if len(_initials(paren.group(1))) >= 2:
            keys.add(_initials(paren.group(1)))
    return {k for k in keys if k}


def apply_finding(finding: Finding, fighters: dict, gyms: dict, geocoder: Geocoder, log=print,
                  model: str = MODEL_LABEL) -> None:
    """Validate a finding and write it into the fighters/gyms registries (in memory)."""
    d = finding.data
    fid = finding.fighter_id
    prev = fighters.get(fid, {})

    sources = [s for s in d.get("sources", []) if _norm_url(s.get("url", "")) in finding.seen_urls]
    dropped = len(d.get("sources", [])) - len(sources)
    confidence = d.get("confidence", "low")
    notes = []
    if not sources and d.get("status") == "found":
        confidence = "low"
    elif d.get("status") == "found" and confidence != "low" and only_listings(sources):
        confidence = "low"
        notes.append("only profile listings as sources: confidence lowered")
    if dropped:
        notes.append(f"dropped {dropped} unverified source URL(s)")

    tap = _tapology_url(d.get("tapology_url"), finding)
    if (d.get("status") != "found" and d.get("previous_gym_status") != "left"
            and prev.get("gym") in gyms and prev.get("status") == "found"):
        # Couldn't confirm or refute the earlier gym: keep its pin (with its old label), retry in a few weeks.
        fighters[fid] = {**prev, "last_attempt": today(), "last_attempt_note": d.get("evidence", "").strip(),
                         **({"tapology": tap} if tap else {})}
        log(f"    {finding.name}: inconclusive, kept {gyms[prev['gym']]['name']} [{prev.get('confidence')}]")
        return

    record: dict[str, Any] = {
        "name": finding.name,
        "status": d.get("status", "not_found"),
        "gym": None,
        "also_trains_at": [s for s in d.get("also_trains_at", []) if s][:4],
        "confidence": confidence,
        "evidence": d.get("evidence", "").strip(),
        "sources": sources[:5],
        "as_of": d.get("as_of") or None,
        "researched_at": today(),
        "method": "ai",
        "model": model,
    }
    if tap or prev.get("tapology"):
        record["tapology"] = tap or prev["tapology"]

    if record["status"] == "found" and d.get("gym_name") and d.get("city"):
        cc = country_code(d.get("country"))
        gid = d.get("known_gym_id") or ""
        if gid not in gyms:
            gid = match_existing_gym(d["gym_name"], d["city"], cc, gyms) or ""
        if not gid:
            gid = slugify(f"{d['gym_name']}-{d['city']}")[:80]
        lat, lon = float(d.get("latitude") or 0), float(d.get("longitude") or 0)
        precision = d.get("coordinate_precision", "approximate")
        if gid in gyms:
            g = gyms[gid]
            # Upgrade a city-level or legacy pin if the research found the building.
            if g.get("precision") in ("city", "legacy") and precision == "exact" and (lat or lon):
                ok = _check_coords(lat, lon, d, geocoder)
                if ok:
                    g.update(lat=round(lat, 5), lon=round(lon, 5), precision=ok)
                if ok == "unverified":
                    notes.append("city not found by geocoder: coordinates unchecked")
            if d["gym_name"] != g["name"] and d["gym_name"] not in g.setdefault("aliases", []):
                g["aliases"].append(d["gym_name"])
        else:
            coords, precision, note = _verified_coords(lat, lon, precision, d, geocoder)
            if coords is None:
                notes.append("could not place gym on map")
                record["status"] = "unplaced"
            else:
                gyms[gid] = {
                    "name": d["gym_name"],
                    "city": d["city"],
                    "region": d.get("region") or None,
                    "country": country_name(cc) or d.get("country"),
                    "cc": cc,
                    "lat": coords[0],
                    "lon": coords[1],
                    "precision": precision,
                    "aliases": [],
                    "added": today(),
                }
            if note:
                notes.append(note)
        if gid in gyms:
            record["gym"] = gid
            address = (d.get("address") or "").strip()
            if address and not gyms[gid].get("address"):
                # Placed on the map from this address by the next full update run (pipeline/address.py).
                gyms[gid]["address"] = address
                gyms[gid]["address_source"] = "research"

    if notes:
        record["notes"] = "; ".join(notes)
    fighters[fid] = record
    gym_label = gyms[record["gym"]]["name"] if record["gym"] else record["status"]
    log(f"    {finding.name}: {gym_label} [{record['confidence']}]" + (f"  ({record['notes']})" if notes else ""))


def _tapology_url(url: str | None, finding: Finding) -> str | None:
    """Keep the Tapology link only if it's a fighter profile the session saw and it matches the name."""
    from .tapology import profile_for
    if not url or _norm_url(url) not in finding.seen_urls:
        return None
    return profile_for(finding.name, url)


def _check_coords(lat: float, lon: float, d: dict, geocoder: Geocoder) -> str | None:
    """The precision to store the coordinates with, or None to reject them. Coordinates the
    geocoder couldn't check against the city are kept but marked "unverified" (internal only)."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    city = geocoder.city(d["city"], d.get("region") or None, d.get("country", ""))
    if city is None:
        return "unverified"
    return "exact" if haversine_km(lat, lon, *city) <= CITY_TOLERANCE_KM else None


def _verified_coords(lat: float, lon: float, precision: str, d: dict, geocoder: Geocoder):
    """Return ((lat, lon), precision, note) after checking against the named city."""
    city = geocoder.city(d["city"], d.get("region") or None, d.get("country", ""))
    valid = -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0)
    if valid and city:
        dist = haversine_km(lat, lon, *city)
        if dist <= CITY_TOLERANCE_KM:
            return (round(lat, 5), round(lon, 5)), precision, None
        return city, "city", f"Research coordinates were {dist:.0f} km from {d['city']}; used city centre"
    if city:
        return city, "city", None
    if valid:
        return (round(lat, 5), round(lon, 5)), "unverified", "city not found by geocoder"
    return None, "none", None
