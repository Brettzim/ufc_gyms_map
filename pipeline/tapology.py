"""Link each ranked fighter to their Tapology profile.

Tapology blocks automated readers, so the exact profile URL comes from, in order:
* Wikidata's "Tapology fighter ID" (P9728), read through Wikipedia's API, which most
  ranked fighters have (see wikidata_links),
* the fighter's Wikipedia page, when it links their Tapology profile (update_links),
* their Wikipedia pages in other languages, which often link it when English doesn't
  (other_language_links), and
* the AI research, which reports the profile when its searches turn it up (research.py).
The site falls back to a Tapology search for the fighter's name when none has one.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import unquote, urlencode

from .common import today

PROFILE_RE = re.compile(r"(?:https?://)?(?:www\.)?tapology\.com/fightcenter/fighters/(\d+)-([a-z0-9-]+)", re.I)
SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}
RECHECK_DAYS = 60
WIKI_API = "https://en.wikipedia.org/w/api.php?"
WIKIDATA_API = "https://www.wikidata.org/w/api.php?"
TAPOLOGY_PROP = "P9728"
PROFILE_URL = "https://www.tapology.com/fightcenter/fighters/{}"


def _tokens(name: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return [t for t in re.split(r"[^a-z0-9]+", folded) if len(t) > 1 and t not in SUFFIXES]


def profile_for(name: str, text: str) -> str | None:
    """The Tapology profile URL in `text` that belongs to `name` (pages link opponents' too)."""
    want = _tokens(name)
    if not want:
        return None
    for pid, slug in PROFILE_RE.findall(text):
        parts = set(slug.lower().split("-"))
        if all(t in parts for t in want) or (want[0] in parts and want[-1] in parts):
            return f"https://www.tapology.com/fightcenter/fighters/{pid}-{slug.lower()}"
    return None


def _age_days(iso: str | None) -> int:
    from datetime import date
    try:
        return (date.today() - date.fromisoformat(iso[:10])).days if iso else 10_000
    except ValueError:
        return 10_000


def update_links(fighters: list[dict], cache: dict, fetch, log=print, pause: float = 0.5) -> int:
    """Look up fighters not checked yet (or misses older than RECHECK_DAYS). Returns how many were found."""
    found = 0
    for f in fighters:
        entry = cache.get(f["id"])
        if not f.get("wiki") or (entry and (entry.get("url") or _age_days(entry.get("checked")) < RECHECK_DAYS)):
            continue
        try:
            url = profile_for(f["name"], fetch(f["wiki"]))
        except Exception as exc:  # a missing page shouldn't stop the update
            log(f"    tapology: {f['name']}: {exc}")
            continue
        cache[f["id"]] = {"url": url, "checked": today()}
        found += bool(url)
        time.sleep(pause)
    return found


def name_matches(name: str, slug: str) -> bool:
    """Does a Tapology slug plausibly belong to `name`? Allows spellings like Spivac/Spivak and
    Volkanovski/"alex-volkanski", rejects a different fighter (Wikidata has the odd wrong ID)."""
    want, have = _tokens(name), _tokens(re.sub(r"^\d+-", "", slug))
    if not want or not have:
        return False
    if set(want) & set(have):
        return True
    a, b = "".join(want), "".join(have)
    windows = [b[i:i + len(a)] for i in range(max(1, len(b) - len(a) + 1))]
    return max(SequenceMatcher(None, a, w).ratio() for w in [b, *windows]) >= 0.6


def _title(wiki_url: str) -> str:
    return unquote(wiki_url.rsplit("/wiki/", 1)[-1]).replace("_", " ")


def _chunks(items: list, n: int):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def _qids(titles: list[str], fetch) -> dict[str, str]:
    """Wikipedia title -> Wikidata item id, following redirects."""
    out: dict[str, str] = {}
    for batch in _chunks(titles, 50):
        data = json.loads(fetch(WIKI_API + urlencode({
            "action": "query", "format": "json", "prop": "pageprops", "ppprop": "wikibase_item",
            "redirects": 1, "titles": "|".join(batch)})))["query"]
        alias = {t: t for t in batch}
        for key in ("normalized", "redirects"):
            for m in data.get(key, []):
                for src, dst in list(alias.items()):
                    if dst == m["from"]:
                        alias[src] = m["to"]
        by_title = {p["title"]: (p.get("pageprops") or {}).get("wikibase_item") for p in data.get("pages", {}).values()}
        for src, dst in alias.items():
            if by_title.get(dst):
                out[src] = by_title[dst]
    return out


def tapology_ids(qids: list[str], fetch) -> dict[str, str]:
    """Wikidata item -> Tapology fighter ID (e.g. "90075-petr-yan"), via Wikipedia's #property."""
    out: dict[str, str] = {}
    sep = "\n@@\n"
    for batch in _chunks(qids, 40):
        text = sep.join(f"{{{{#property:{TAPOLOGY_PROP}|from={q}}}}}" for q in batch)
        data = json.loads(fetch(WIKI_API + urlencode({
            "action": "expandtemplates", "format": "json", "prop": "wikitext", "title": "Tapology", "text": text})))
        values = data["expandtemplates"]["wikitext"].split(sep.strip("\n"))
        for q, v in zip(batch, values):
            v = v.strip().split(",")[0].strip()
            # "90075-petr-yan", or Tapology's older form without the number ("amanda-nunes-lioness-of-the-ring")
            if re.fullmatch(r"(?:\d+-)?[a-z][a-z0-9-]*", v, re.I):
                out[q] = v.lower()
    return out


def _search_qid(name: str, fetch) -> str | None:
    """Wikidata item of a fighter who has no English Wikipedia article (name must match, and be an MMA fighter)."""
    data = json.loads(fetch(WIKIDATA_API + urlencode({
        "action": "wbsearchentities", "format": "json", "language": "en", "type": "item", "limit": 5, "search": name})))
    want = _tokens(name)
    for hit in data.get("search", []):
        desc = (hit.get("description") or "").lower()
        if _tokens(hit.get("label", "")) == want and ("martial" in desc or "fighter" in desc):
            return hit["id"]
    return None


def wikidata_links(fighters: list[dict], cache: dict, fetch, log=print) -> int:
    """Set every ranked fighter's profile from Wikidata's Tapology ID, where it has one. Returns how many changed.

    A handful of API calls covers all ~180 fighters, so this runs every time and Wikidata wins over
    links picked out of page text.
    """
    try:
        qids = _qids([_title(f["wiki"]) for f in fighters if f.get("wiki")], fetch)
    except Exception as exc:
        log(f"    tapology: Wikipedia API: {exc}")
        return 0
    by_fighter = {f["id"]: qids.get(_title(f["wiki"])) for f in fighters if f.get("wiki")}
    for f in fighters:
        if f.get("wiki") or (cache.get(f["id"]) or {}).get("url"):
            continue
        try:  # no English article: look the fighter up on Wikidata itself
            by_fighter[f["id"]] = _search_qid(f["name"], fetch)
        except Exception as exc:
            log(f"    tapology: Wikidata search for {f['name']}: {exc}")
    try:
        ids = tapology_ids(sorted({q for q in by_fighter.values() if q}), fetch)
    except Exception as exc:
        log(f"    tapology: Wikidata property lookup: {exc}")
        return 0
    changed = 0
    names = {f["id"]: f["name"] for f in fighters}
    for fid, q in by_fighter.items():
        if q and q in ids:
            url = PROFILE_URL.format(ids[q])
            if not name_matches(names[fid], ids[q]):
                log(f"    tapology: ignoring Wikidata's {ids[q]} for {names[fid]} (name doesn't match)")
                if (cache.get(fid) or {}).get("url") == url:
                    del cache[fid]
                continue
            if (cache.get(fid) or {}).get("url") != url:
                changed += 1
            cache[fid] = {"url": url, "checked": today(), "via": "wikidata"}
    return changed


LANG_ORDER = ["pt", "es", "ru", "pl", "fr", "de", "it", "uk", "nl", "ka", "zh", "ja", "ko", "sv", "cs"]


def other_language_links(fighters: list[dict], cache: dict, fetch, log=print, pause: float = 0.2, max_langs: int = 8) -> int:
    """For fighters still without a profile, look for the link on their other-language Wikipedia pages."""
    found = 0
    for f in fighters:
        entry = cache.get(f["id"]) or {}
        if not f.get("wiki") or entry.get("url") or _age_days(entry.get("langs_checked")) < RECHECK_DAYS:
            continue
        try:
            data = json.loads(fetch(WIKI_API + urlencode({
                "action": "query", "format": "json", "prop": "langlinks", "lllimit": 500, "titles": _title(f["wiki"])})))
            links = {l["lang"]: l["*"] for p in data["query"]["pages"].values() for l in p.get("langlinks", [])}
        except Exception as exc:
            log(f"    tapology: {f['name']}: {exc}")
            continue
        url = None
        for lang in sorted(links, key=lambda l: LANG_ORDER.index(l) if l in LANG_ORDER else 99)[:max_langs]:
            try:
                page = json.loads(fetch(f"https://{lang}.wikipedia.org/w/api.php?" + urlencode({
                    "action": "query", "format": "json", "prop": "extlinks", "ellimit": 500, "titles": links[lang]})))
                ext = " ".join(e["*"] for p in page["query"]["pages"].values() for e in p.get("extlinks", []))
            except Exception:
                continue
            url = profile_for(f["name"], ext)
            time.sleep(pause)
            if url:
                break
        cache[f["id"]] = {**entry, "url": url, "checked": entry.get("checked") or today(), "langs_checked": today()}
        if url:
            cache[f["id"]]["via"] = "wikipedia-other-language"
        found += bool(url)
    return found
