"""AI-assisted gym research with Claude + live web search.

For each fighter Claude searches the web (and may read the fighter's Wikipedia
page), then reports its findings by calling the strict `record_gym` tool, so the
answer always arrives as schema-valid JSON. The pipeline then checks that answer
before trusting it:

* every source URL must be one Claude actually retrieved (no invented links);
* the gym coordinates must fall within ~40 km of the city it names, checked
  against OpenStreetMap; otherwise the city's coordinates are used instead;
* gyms are matched to a canonical registry so "AKA" and "American Kickboxing
  Academy" end up as one pin.

Results are cached per fighter in data/fighters.json, so a weekly run only pays
for fighters who are new to the rankings (plus a few stale re-checks).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any

from .common import country_code, country_name, slugify, today
from .geo import Geocoder, haversine_km

# Sonnet handles search-and-extract well at half Opus's token price. Set GYM_RESEARCH_MODEL to change it.
MODEL = os.environ.get("GYM_RESEARCH_MODEL") or "claude-sonnet-5-5"   # empty = default
EFFORT = os.environ.get("GYM_RESEARCH_EFFORT") or "medium"
MAX_TOKENS = 16000
MAX_REQUESTS_PER_FIGHTER = 8      # pause_turn resumes + one nudge
CITY_TOLERANCE_KM = 40

# Rough list prices (USD per million tokens) for the cost estimate printed after a run.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
WEB_SEARCH_PRICE = 10.00 / 1000   # per search

RECORD_TOOL: dict[str, Any] = {
    "name": "record_gym",
    "description": (
        "Record your final finding for this fighter. Call it exactly once, after "
        "researching, and do not call it before you have searched."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "status", "gym_name", "known_gym_id", "city", "region", "country",
            "latitude", "longitude", "coordinate_precision", "also_trains_at",
            "confidence", "as_of", "evidence", "sources", "previous_gym_status", "tapology_url",
        ],
        "properties": {
            "status": {"type": "string", "enum": ["found", "not_found"],
                       "description": "not_found only if no source names any gym for this fighter."},
            "gym_name": {"type": "string",
                         "description": "Primary current gym/team, official name. Empty if not_found."},
            "known_gym_id": {"type": "string",
                             "description": "id from the known-gyms list if it is the same gym and location, else empty string."},
            "city": {"type": "string"},
            "region": {"type": "string", "description": "State/province, or empty string."},
            "country": {"type": "string", "description": "Country of the gym (not the fighter)."},
            "latitude": {"type": "number", "description": "Gym building latitude; 0 if unknown."},
            "longitude": {"type": "number", "description": "Gym building longitude; 0 if unknown."},
            "coordinate_precision": {"type": "string", "enum": ["exact", "approximate", "city"],
                                     "description": "exact = the gym's street address; city = city centre."},
            "also_trains_at": {"type": "array", "items": {"type": "string"},
                               "description": "Other gyms they regularly use for camps (may be empty)."},
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "as_of": {"type": "string",
                      "description": "Date (YYYY-MM or YYYY-MM-DD) of the most recent source confirming it."},
            "evidence": {"type": "string", "description": "One or two sentences: what the sources say."},
            "tapology_url": {
                "type": "string",
                "description": "The fighter's Tapology profile (tapology.com/fightcenter/fighters/...) if it appeared "
                               "in your results, else empty string. Don't search just for this.",
            },
            "previous_gym_status": {
                "type": "string", "enum": ["no_previous", "still_current", "left", "unclear"],
                "description": "What happened to the previously recorded gym, if one was given: still_current if "
                               "sources confirm it, left if sources show the fighter moved away from it, unclear "
                               "if you could not tell. no_previous if none was given.",
            },
            "sources": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["url", "title"],
                    "properties": {"url": {"type": "string"}, "title": {"type": "string"}},
                },
                "description": "URLs you actually opened or saw in search results that support the answer.",
            },
        },
    },
}

TOOLS: list[dict[str, Any]] = [
    {"type": "web_search_20260318", "name": "web_search", "max_uses": 6},
    {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 3},
    RECORD_TOOL,
]

SYSTEM_RULES = """\
You research where professional MMA fighters currently train, for a public map of \
the gyms behind the UFC's ranked fighters.

When sources disagree or none is fully conclusive, pick the gym the evidence supports \
best and record it, with confidence set to match (low if it is a judgement call). \
Recent fight-camp coverage outweighs an older team listing (Wikipedia, UFC.com, \
Tapology), which can lag behind a move. Use "not_found" only if no source names any gym.

How to research:
- Search the web. Prefer recent sources: fight-week interviews, UFC.com athlete \
pages, Tapology/Sherdog team listings, reputable MMA news, gym and fighter social \
posts. Wikipedia is a useful lead but often stale.
- Fighters switch teams. Look for the most recent camp, and note the date of the \
newest source that confirms it.
- "Primary gym" = where they run their fight camps now. If they split time, pick the \
one most associated with their recent fights and list the others in also_trains_at.
- Many gyms share a name or are affiliates (e.g. American Top Team has many \
locations). Identify the specific location (city) they train at.
- Coordinates: give the gym building's location if you can find its address; \
otherwise the city centre with coordinate_precision "city". Never guess an address.
- If the gym is in the known-gyms list below (same gym AND same location), set \
known_gym_id to its id and reuse that exact name. Otherwise leave known_gym_id empty.
- Only cite URLs that appeared in your search results or that you fetched.
- If a previously recorded gym is given, say what happened to it in previous_gym_status. \
Use "left" only when a source shows the move; if you simply found nothing, use "unclear".

When done, call record_gym exactly once."""


class ResearchError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0
    searches: int = 0
    requests: int = 0

    def add(self, u: Any) -> None:
        self.requests += 1
        self.input_tokens += getattr(u, "input_tokens", 0) or 0
        self.output_tokens += getattr(u, "output_tokens", 0) or 0
        self.cache_read += getattr(u, "cache_read_input_tokens", 0) or 0
        self.cache_write += getattr(u, "cache_creation_input_tokens", 0) or 0
        stu = getattr(u, "server_tool_use", None)
        self.searches += (getattr(stu, "web_search_requests", 0) or 0) if stu else 0

    def merge(self, other: "Usage") -> None:
        for k in ("input_tokens", "output_tokens", "cache_read", "cache_write", "searches", "requests"):
            setattr(self, k, getattr(self, k) + getattr(other, k))

    def cost(self, model: str = MODEL) -> float:
        pin, pout = PRICES.get(model, PRICES["claude-opus-5-5"])  # unknown model: estimate high
        return (
            self.input_tokens * pin
            + self.cache_write * pin * 1.25
            + self.cache_read * pin * 0.1
            + self.output_tokens * pout
        ) / 1e6 + self.searches * WEB_SEARCH_PRICE


@dataclass
class Finding:
    fighter_id: str
    name: str
    data: dict[str, Any]
    seen_urls: set[str] = field(default_factory=set)
    usage: Usage = field(default_factory=Usage)
    tool_errors: list[str] = field(default_factory=list)   # web search / fetch error codes


# ══════════════════════════════════════════════════════════════════════════════
# Talking to Claude
# ══════════════════════════════════════════════════════════════════════════════

def known_gyms_block(gyms: dict[str, dict], overrides: dict | None = None) -> str:
    """The gym list Claude picks known_gym_id from, with the owner's manual gym fixes applied."""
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


def _collect_urls(content: list[Any], into: set[str], errors: list[str] | None = None) -> None:
    """Record every URL the server tools returned, and any error codes they reported."""
    for block in content:
        btype = getattr(block, "type", "")
        if btype not in ("web_search_tool_result", "web_fetch_tool_result"):
            continue
        res = getattr(block, "content", None)
        if btype == "web_search_tool_result" and isinstance(res, list):
            for r in res:
                url = getattr(r, "url", None)
                if url:
                    into.add(_norm_url(url))
            continue
        code = getattr(res, "error_code", None)  # an error result is an object with error_code
        if code is not None:
            if errors is not None:
                errors.append(f"{btype.split('_')[1]}:{code}")
            continue
        url = getattr(res, "url", None)
        if url:
            into.add(_norm_url(url))


def research_fighter(client: Any, fighter: dict, known_gyms_text: str) -> Finding:
    """Run one research conversation. `client` is an anthropic.Anthropic()."""
    finding = Finding(fighter_id=fighter["id"], name=fighter["name"], data={})
    system = [
        {"type": "text", "text": SYSTEM_RULES},
        {"type": "text", "text": known_gyms_text, "cache_control": {"type": "ephemeral"}},
    ]
    messages: list[dict[str, Any]] = [{"role": "user", "content": fighter_prompt(fighter)}]
    container_id: str | None = None
    nudged = False

    for _ in range(MAX_REQUESTS_PER_FIGHTER):
        kwargs: dict[str, Any] = dict(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            tools=TOOLS,
            messages=messages,
            thinking={"type": "adaptive"},
            output_config={"effort": EFFORT},
        )
        if "haiku" not in MODEL:  # Haiku has no server-side fallback
            # If a safety classifier declines, retry on a fallback model server-side.
            kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        if container_id:
            kwargs["container"] = container_id
        resp = client.beta.messages.create(**kwargs)
        finding.usage.add(resp.usage)
        container = getattr(resp, "container", None)
        if container is not None and getattr(container, "id", None):
            container_id = container.id
        _collect_urls(resp.content, finding.seen_urls, finding.tool_errors)

        if resp.stop_reason == "refusal":
            raise ResearchError("request declined")
        if resp.stop_reason == "pause_turn":
            # Long server-side tool turn; send it back unchanged and the server resumes.
            messages.append({"role": "assistant", "content": resp.content})
            continue

        calls = [b for b in resp.content if getattr(b, "type", "") == "tool_use" and b.name == "record_gym"]
        if calls:
            finding.data = dict(calls[-1].input)
            verified = [s for s in finding.data.get("sources", []) if _norm_url(s.get("url", "")) in finding.seen_urls]
            search_failed = [e for e in finding.tool_errors if e.startswith("search:")]
            if search_failed and not verified:
                # Searches failed, so the answer isn't based on anything: keep the old record, retry later.
                # (Failed page fetches alone don't count: many sites block automated readers.)
                codes = ", ".join(sorted(set(search_failed)))
                err = ResearchError(f"web tools failed ({codes})", retryable=True)
                err.usage = finding.usage
                raise err
            return finding
        if resp.stop_reason == "max_tokens":
            raise ResearchError("ran out of tokens before answering")
        if nudged:
            break
        messages.append({"role": "assistant", "content": resp.content})
        messages.append({"role": "user", "content": "Please call record_gym now with your findings."})
        nudged = True

    raise ResearchError(f"no record_gym call after {MAX_REQUESTS_PER_FIGHTER} requests")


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
                  model: str = MODEL) -> None:
    """Validate a finding and write it into the fighters/gyms registries (in memory)."""
    d = finding.data
    fid = finding.fighter_id
    prev = fighters.get(fid, {})

    sources = [s for s in d.get("sources", []) if _norm_url(s.get("url", "")) in finding.seen_urls]
    dropped = len(d.get("sources", [])) - len(sources)
    confidence = d.get("confidence", "low")
    if not sources and d.get("status") == "found":
        confidence = "low"
    notes = []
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
            # Upgrade a city-level or legacy pin if Claude found the building.
            if g.get("precision") in ("city", "legacy") and precision == "exact" and (lat or lon):
                ok = _check_coords(lat, lon, d, geocoder)
                if ok:
                    g.update(lat=round(lat, 5), lon=round(lon, 5), precision="exact")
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

    if notes:
        record["notes"] = "; ".join(notes)
    fighters[fid] = record
    gym_label = gyms[record["gym"]]["name"] if record["gym"] else record["status"]
    log(f"    {finding.name}: {gym_label} [{record['confidence']}]" + (f"  ({record['notes']})" if notes else ""))


def _tapology_url(url: str | None, finding: Finding) -> str | None:
    """Keep the model's Tapology link only if it's a fighter profile it actually saw and it matches the name."""
    from .tapology import profile_for
    if not url or _norm_url(url) not in finding.seen_urls:
        return None
    return profile_for(finding.name, url)


def _check_coords(lat: float, lon: float, d: dict, geocoder: Geocoder) -> bool:
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return False
    city = geocoder.city(d["city"], d.get("region") or None, d.get("country", ""))
    return city is None or haversine_km(lat, lon, *city) <= CITY_TOLERANCE_KM


def _verified_coords(lat: float, lon: float, precision: str, d: dict, geocoder: Geocoder):
    """Return ((lat, lon), precision, note) after checking against the named city."""
    city = geocoder.city(d["city"], d.get("region") or None, d.get("country", ""))
    valid = -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0)
    if valid and city:
        dist = haversine_km(lat, lon, *city)
        if dist <= CITY_TOLERANCE_KM:
            return (round(lat, 5), round(lon, 5)), precision, None
        return city, "city", f"AI coordinates were {dist:.0f} km from {d['city']}; used city centre"
    if city:
        return city, "city", None
    if valid:
        return (round(lat, 5), round(lon, 5)), "unverified", "city not found by geocoder"
    return None, "none", None
