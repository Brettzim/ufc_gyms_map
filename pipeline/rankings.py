"""Fetch the official UFC rankings (champion + top 15 per division, plus P4P).

Two sources, merged:

* **ufc.com/rankings** — the official source. Its CDN often blocks cloud/datacenter
  IPs (GitHub Actions included), so it is attempted but never required.
* **Wikipedia "UFC rankings"** — its "media rankings" sections mirror the official
  list, usually within a day, and add nationality, record, rank movement, last/next
  fight and the date the rankings were released.

If ufc.com answers and looks sane, its ranks win and Wikipedia enriches them.
Otherwise the Wikipedia ranks are used on their own.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime
from typing import Any

import requests
from bs4 import BeautifulSoup, Tag

from .common import DIVISIONS, USER_AGENT, country_code, division_id, now_iso, slugify

UFC_URL = "https://www.ufc.com/rankings"
WIKI_URL = "https://en.wikipedia.org/wiki/UFC_rankings"

RANK_RE = re.compile(r"^(C|IC|\d{1,2})\s*(\(T\))?$")


class RankingsError(RuntimeError):
    pass


def _get(url: str, *, attempts: int = 3) -> str:
    last: Exception | None = None
    for i in range(attempts):
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
            if r.status_code == 429 and i < attempts - 1:
                time.sleep(int(r.headers.get("Retry-After", "0") or 0) or 10 * (i + 1))
                continue
            r.raise_for_status()
            return r.text
        except requests.RequestException as exc:
            last = exc
            if i < attempts - 1:
                time.sleep(3 * (i + 1))
    raise RankingsError(f"GET {url} failed: {last}")


def rank_num(rank: str) -> int:
    """Sort key: C=0, IC=0.5→ represented as 0 too (interim follows champ), else int."""
    if rank == "C":
        return 0
    if rank == "IC":
        return 0
    return int(rank)


# ══════════════════════════════════════════════════════════════════════════════
# Wikipedia
# ══════════════════════════════════════════════════════════════════════════════

def _flat_headers(table: Tag) -> list[str]:
    """Expand a two-row header (with colspans) into flat names like 'Next fight/Event'."""
    rows = table.select("tr")
    top, sub = rows[0].select("th"), rows[1].select("th") if len(rows) > 1 else []
    names: list[str] = []
    sub_iter = iter(c.get_text(" ", strip=True) for c in sub)
    for th in top:
        label = th.get_text(" ", strip=True)
        span = int(th.get("colspan", 1))
        if span == 1:
            names.append(label)
        else:
            for _ in range(span):
                names.append(f"{label}/{next(sub_iter, '')}")
    return names


def _movement(cell: Tag | None) -> int | str | None:
    if cell is None:
        return None
    img = cell.select_one("img")
    alt = (img.get("alt") or "").lower() if img else ""
    txt = cell.get_text(strip=True).replace("−", "-").replace("–", "-")
    if "new" in alt:
        return "new"
    if "steady" in alt:
        return 0
    m = re.search(r"[+-]?\d+", txt)
    if m:
        return int(m.group(0))
    return None


def _cell(cells: list[Tag], headers: list[str], name: str) -> Tag | None:
    for i, h in enumerate(headers):
        if h == name and i < len(cells):
            return cells[i]
    return None


def _text(cell: Tag | None) -> str | None:
    if cell is None:
        return None
    t = re.sub(r"\[\s*\d+\s*\]", "", cell.get_text(" ", strip=True)).strip()
    return t or None


def parse_wikipedia(html: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    divisions: dict[str, list[dict]] = {}
    released: str | None = None
    released_note: str | None = None
    h2_text = ""
    h3_text = ""

    for el in soup.select("div.mw-heading2, div.mw-heading3, table.wikitable, p, div.hatnote"):
        cls = el.get("class") or []
        if "mw-heading2" in cls:
            h2_text = el.get_text(" ", strip=True)
            continue
        if "mw-heading3" in cls:
            h3_text = el.get_text(" ", strip=True).replace("[ edit ]", "").replace("[edit]", "").strip()
            continue
        if "media rankings" not in h2_text.lower():
            continue  # skip Wikipedia's own "meta rankings" — not official
        if el.name != "table":
            m = re.search(r"Rankings released on ([A-Z][a-z]+ \d{1,2}, \d{4})(?:,\s*(after [^\[]+))?", el.get_text(" ", strip=True))
            if m and not released:
                released = datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
                released_note = re.sub(r"\s+\.", ".", (m.group(2) or "")).strip().rstrip(".") or None
            continue

        div = division_id(h3_text)
        if not div or div in divisions:
            continue
        headers = _flat_headers(el)
        fighters: list[dict] = []
        for tr in el.select("tr"):
            cells = tr.select("th, td")
            if not cells:
                continue
            m = RANK_RE.match(cells[0].get_text(" ", strip=True))
            if not m:
                continue
            name_cell = _cell(cells, headers, "Fighter")
            if name_cell is None:
                continue
            link = name_cell.select_one("a[href]")
            name = _text(name_cell)
            if not name:
                continue
            nat_cell = _cell(cells, headers, "ISO")
            flag = nat_cell.select_one("img") if nat_cell else None
            nat_name = (flag.get("alt") if flag else None) or None
            href = link.get("href") if link else None
            wiki = None
            if href and "redlink" not in href:
                wiki = href if href.startswith("http") else "https://en.wikipedia.org" + href
            entry = {
                "rank": m.group(1),
                "tied": bool(m.group(2)),
                "name": name,
                "id": slugify(name),
                "nationality": nat_name,
                "cc": country_code(nat_name),
                "record": _text(_cell(cells, headers, "Record")),
                "movement": _movement(_cell(cells, headers, "M")),
                "wiki": wiki,
            }
            if div.endswith("p4p"):
                entry["weight_class"] = _text(_cell(cells, headers, "Weight class"))
            else:
                result = _text(_cell(cells, headers, "Last fight/Result"))
                event = _text(_cell(cells, headers, "Last fight/Event"))
                opp = _text(_cell(cells, headers, "Last fight/Opponent"))
                if event:
                    entry["last_fight"] = {"result": result, "event": event, "opponent": opp}
                n_event = _text(_cell(cells, headers, "Next fight/Event"))
                n_opp = _text(_cell(cells, headers, "Next fight/Opponent"))
                if n_event and n_event.upper() != "TBD":
                    entry["next_fight"] = {"event": n_event, "opponent": n_opp}
            fighters.append(entry)
        if fighters:
            divisions[div] = fighters

    return {
        "source": "wikipedia",
        "source_url": WIKI_URL,
        "released": released,
        "released_note": released_note,
        "divisions": divisions,
    }


# ══════════════════════════════════════════════════════════════════════════════
# ufc.com
# ══════════════════════════════════════════════════════════════════════════════

def _ufc_movement(cell: Tag | None) -> int | str | None:
    if cell is None:
        return None
    txt = cell.get_text(" ", strip=True)
    if not txt:
        return 0
    if txt.upper().startswith("NR") or "new" in txt.lower():
        return "new"
    m = re.search(r"(increased|decreased) by\s*(\d+)", txt, re.I)
    if m:
        n = int(m.group(2))
        return n if m.group(1).lower() == "increased" else -n
    return None


def parse_ufc(html: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    # The page also carries a second "meta rankings" view; only block_1 is the official list.
    root = soup.select_one(".view-display-id-block_1") or soup
    divisions: dict[str, list[dict]] = {}
    for group in root.select(".view-grouping"):
        header = group.select_one(".view-grouping-header")
        if not header:
            continue
        div = division_id(header.get_text(" ", strip=True).replace("Top Rank", ""))
        if not div or div in divisions:
            continue
        p4p = div.endswith("p4p")
        fighters: list[dict] = []
        champ = group.select_one(".rankings--athlete--champion .info h5 a")
        if champ and not p4p:  # P4P repeats its "top rank" athlete as row 1
            name = champ.get_text(strip=True)
            fighters.append({"rank": "C", "tied": False, "name": name, "id": slugify(name),
                             "ufc_url": _ufc_link(champ), "movement": None})
        seen: dict[str, int] = {}
        for row in group.select("tbody tr"):
            rank_el = row.select_one(".views-field-weight-class-rank")
            name_el = row.select_one(".views-field-title a")
            if not rank_el or not name_el:
                continue
            rank = rank_el.get_text(strip=True)
            if not rank.isdigit():
                continue
            seen[rank] = seen.get(rank, 0) + 1
            name = name_el.get_text(strip=True)
            fighters.append({"rank": rank, "tied": False, "name": name, "id": slugify(name),
                             "ufc_url": _ufc_link(name_el),
                             "movement": _ufc_movement(row.select_one(".views-field-weight-class-rank-change"))})
        for f in fighters:
            f["tied"] = seen.get(f["rank"], 0) > 1
        if fighters:
            divisions[div] = fighters
    return {"source": "ufc.com", "source_url": UFC_URL, "released": None,
            "released_note": None, "divisions": divisions}


def _ufc_link(a: Tag) -> str | None:
    href = a.get("href")
    if not href:
        return None
    return href if href.startswith("http") else "https://www.ufc.com" + href


# ══════════════════════════════════════════════════════════════════════════════
# Merge + validation
# ══════════════════════════════════════════════════════════════════════════════

def _token_key(name: str) -> str:
    return "-".join(sorted(slugify(name).split("-")))


def _similar_names(a: str, b: str) -> bool:
    ta, tb = set(slugify(a).split("-")), set(slugify(b).split("-"))
    return bool(ta & tb) or slugify(a).replace("-", "") == slugify(b).replace("-", "")


def validate(snapshot: dict) -> list[str]:
    """Return a list of problems; an empty list means the snapshot looks sane."""
    problems = []
    divs = snapshot.get("divisions", {})
    for d in DIVISIONS:
        fighters = divs.get(d["id"], [])
        if len(fighters) < 12:
            problems.append(f"{d['name']}: only {len(fighters)} fighters")
        if fighters and fighters[0]["rank"] not in ("C", "IC"):
            problems.append(f"{d['name']}: no champion listed first")
        if len({f['id'] for f in fighters}) != len(fighters):
            problems.append(f"{d['name']}: duplicate fighters")
    # A name cell holding a sentence is vandalism or a parsing error, not a fighter.
    odd = [f["name"] for fs in divs.values() for f in fs
           if len(f.get("name") or "") > 40 or len((f.get("name") or "").split()) > 5]
    if odd:
        problems.append(f"implausible fighter names: {odd[:3]}")
    return problems


def merge(primary: dict, enrich: dict | None) -> dict:
    """Keep primary's ranks; copy enrichment fields from the other source by name."""
    if not enrich:
        return primary
    by_id: dict[str, dict] = {}
    by_tokens: dict[str, dict] = {}
    for fighters in enrich["divisions"].values():
        for f in fighters:
            by_id.setdefault(f["id"], f)
            by_tokens.setdefault(_token_key(f["name"]), f)
    out = json.loads(json.dumps(primary))
    for div, fighters in out["divisions"].items():
        enrich_div = {f["id"]: f for f in enrich["divisions"].get(div, [])}
        by_rank: dict[str, list[dict]] = {}
        for f in enrich["divisions"].get(div, []):
            by_rank.setdefault(f["rank"], []).append(f)
        for f in fighters:
            src = by_id.get(f["id"]) or by_tokens.get(_token_key(f["name"]))
            if not src:
                # Same division + same rank + a shared name part ("Mizuki" / "Mizuki Inoue").
                src = next((c for c in by_rank.get(f["rank"], []) if _similar_names(f["name"], c["name"])), None)
            if not src:
                continue
            f["name"] = src["name"]
            for key in ("nationality", "cc", "record", "wiki", "ufc_url", "last_fight", "next_fight", "weight_class"):
                if src.get(key) is not None and f.get(key) is None:
                    f[key] = src[key]
            # Wikipedia's movement is only meaningful if both sources agree on the rank.
            same = enrich_div.get(src["id"])
            if f.get("movement") is None and same and same["rank"] == f["rank"]:
                f["movement"] = same.get("movement")
            f["id"] = src["id"]  # use one id scheme everywhere
    out["released"] = out.get("released") or enrich.get("released")
    out["released_note"] = out.get("released_note") or enrich.get("released_note")
    out["enriched_from"] = enrich["source"]
    return out


# ══════════════════════════════════════════════════════════════════════════════
# Cleaning
# ══════════════════════════════════════════════════════════════════════════════
# Wikipedia is world-editable, and these strings end up in the research brief that an AI session
# reads (and on the site). Keep only what a name, record or link can contain, so a rankings cell
# can't carry anything that reads like an instruction or markup.

_NAME_BAD = re.compile(r"[^\w .'’\-]", re.UNICODE)
_TEXT_BAD = re.compile(r"[^\w .,'’()/:&#+\-–]", re.UNICODE)
_LINKS = {
    "wiki": re.compile(r"^https://en\.wikipedia\.org/wiki/[^\s\"<>`]{1,200}$"),
    "ufc_url": re.compile(r"^https://www\.ufc\.com/(index%2ephp/)?athlete/[A-Za-z0-9%._-]{1,120}$"),
}


def clean_text(value, limit: int = 80, bad: re.Pattern = _TEXT_BAD):
    """Letters, digits and a little punctuation, single-spaced, at most `limit` characters."""
    if not isinstance(value, str):
        return value
    value = re.sub(r"\s+", " ", bad.sub(" ", value.replace("_", " "))).strip()
    return value[:limit].strip() or None


def sanitize(snapshot: dict) -> dict:
    """Clean every scraped string in a rankings snapshot, in place; drops entries left nameless."""
    for div, fighters in snapshot.get("divisions", {}).items():
        kept = []
        for f in fighters:
            f["name"] = clean_text(f.get("name"), 60, _NAME_BAD)
            if not f["name"]:
                continue
            f["id"] = slugify(f["name"])
            for key in ("nationality", "record", "weight_class"):
                if key in f:
                    f[key] = clean_text(f[key], 40)
            for key in ("last_fight", "next_fight"):
                if isinstance(f.get(key), dict):
                    f[key] = {k: clean_text(v) for k, v in f[key].items()}
            for key, pattern in _LINKS.items():
                if f.get(key) and not pattern.match(f[key]):
                    f[key] = None
            kept.append(f)
        snapshot["divisions"][div] = kept
    if isinstance(snapshot.get("released_note"), str):
        snapshot["released_note"] = clean_text(snapshot["released_note"], 120)
    return snapshot


def fingerprint(snapshot: dict) -> str:
    """Stable hash of who is ranked where — used to detect a new rankings release."""
    core = {d: sorted((f["rank"], f["id"]) for f in fs) for d, fs in sorted(snapshot["divisions"].items())}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:16]


def fetch_rankings(prefer: str = "auto", log=print) -> dict:
    """Fetch, validate and merge. `prefer` is 'auto', 'ufc' or 'wikipedia'."""
    wiki = ufc = None
    try:
        wiki = parse_wikipedia(_get(WIKI_URL))
        probs = validate(wiki)
        if probs:
            log(f"  Wikipedia rankings look incomplete: {probs}")
            wiki = None
        else:
            log(f"  Wikipedia: {sum(len(v) for v in wiki['divisions'].values())} entries, released {wiki['released']}")
    except Exception as exc:  # noqa: BLE001 - any failure just means "source unavailable"
        log(f"  Wikipedia unavailable: {exc}")

    if prefer in ("auto", "ufc"):
        try:
            ufc = parse_ufc(_get(UFC_URL, attempts=1))
            probs = validate(ufc)
            if probs:
                log(f"  ufc.com parsed but looks wrong, ignoring: {probs[:3]}")
                ufc = None
            else:
                log(f"  ufc.com: {sum(len(v) for v in ufc['divisions'].values())} entries")
        except Exception as exc:  # noqa: BLE001
            log(f"  ufc.com unavailable ({exc}); using Wikipedia")

    if ufc and prefer != "wikipedia":
        snap = merge(ufc, wiki)
    elif wiki:
        snap = wiki
    else:
        raise RankingsError("No rankings source available")

    sanitize(snap)
    snap["fetched_at"] = now_iso()
    snap["fingerprint"] = fingerprint(snap)
    if wiki and ufc:
        if snap["fingerprint"] != fingerprint(wiki):
            log("  note: ufc.com and Wikipedia differ (Wikipedia may lag a release)")
    return snap
