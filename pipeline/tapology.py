"""Link each ranked fighter to their Tapology profile.

Tapology blocks automated readers, so the exact profile URL comes from two places:
* the fighter's Wikipedia page, when it links their Tapology profile (checked here), and
* the AI research, which reports the profile when its searches turn it up (research.py).
The site falls back to a Tapology search for the fighter's name when neither has one.
"""

from __future__ import annotations

import re
import time
import unicodedata

from .common import today

PROFILE_RE = re.compile(r"(?:https?://)?(?:www\.)?tapology\.com/fightcenter/fighters/(\d+)-([a-z0-9-]+)", re.I)
SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}
RECHECK_DAYS = 60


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
