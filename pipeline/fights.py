"""Fight records of the ranked fighters, for the Fight Web page (site/fight-web/).

UFC.com's athlete pages refuse automated requests, so the records come from each fighter's English
Wikipedia page, whose "Mixed martial arts record" table lists every professional fight: result,
opponent (with a link to their page), method, event, date, round and time.

    data/fights.json        one entry per ranked fighter: when it was read, the record, the fights
    site/data/fights.json   what the page loads: each ranked fighter's fights, opponents as ranked
                            fighter ids where they are ranked, and the names of the others

A fighter's page is read again when the rankings show a different record (a new fight) or the
entry is more than REFRESH_DAYS old, so a normal weekly run reads only a handful of pages.

    python -m pipeline.fights          refresh the cache and rebuild site/data/fights.json
"""

from __future__ import annotations

import re
import time
from datetime import date, datetime
from urllib.parse import quote, unquote, urlparse

from bs4 import BeautifulSoup, Tag

from .common import DATA_DIR, RANKINGS_PATH, SITE_DATA_DIR, read_json, slugify, today, write_json

FIGHTS_PATH = DATA_DIR / "fights.json"
SITE_FIGHTS_PATH = SITE_DATA_DIR / "fights.json"
REFRESH_DAYS = 30
RESULTS = {"win": "W", "loss": "L", "draw": "D", "nc": "NC", "no contest": "NC"}


def _wiki_title(url: str | None) -> str:
    """'https://en.wikipedia.org/wiki/Petr_Yan' -> 'petr yan' (for matching links to fighters)."""
    if not url:
        return ""
    path = urlparse(url).path
    if "/wiki/" not in path:
        return ""
    return unquote(path.split("/wiki/", 1)[1]).split("#")[0].replace("_", " ").strip().lower()


def _render_url(wiki_url: str) -> str:
    title = unquote(urlparse(wiki_url).path.split("/wiki/", 1)[1])
    return f"https://en.wikipedia.org/w/index.php?title={quote(title)}&action=render"


def _rows(table: Tag) -> list[list[Tag]]:
    """The table's rows as cell lists, with cells that span several rows repeated in each."""
    out: list[list[Tag]] = []
    pending: dict[int, tuple[Tag, int]] = {}  # column -> (cell, rows still to fill)
    for tr in table.find_all("tr"):
        cells = tr.find_all(["td", "th"], recursive=False)
        row: list[Tag] = []
        col = 0
        it = iter(cells)
        while True:
            if col in pending:
                cell, left = pending[col]
                row.append(cell)
                if left <= 1:
                    del pending[col]
                else:
                    pending[col] = (cell, left - 1)
                col += 1
                continue
            cell = next(it, None)
            if cell is None:
                break
            span = int(re.sub(r"\D", "", cell.get("rowspan", "1")) or 1)
            if span > 1:
                pending[col] = (cell, span - 1)
            row.append(cell)
            col += 1
        out.append(row)
    return out


def _date(cell: Tag) -> str | None:
    sort = cell.find(attrs={"data-sort-value": True})
    if sort:
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", sort["data-sort-value"])
        if m:
            return "-".join(m.groups())
    text = " ".join(cell.get_text(" ", strip=True).split())
    for fmt in ("%B %d, %Y", "%d %B %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _record_table(soup: BeautifulSoup) -> Tag | None:
    """The professional MMA record table: the first record table under "Mixed martial arts record"
    (skipping amateur and exhibition sections), or failing that the first such table on the page."""
    def is_record(t: Tag) -> bool:
        first = t.find("tr")
        heads = " ".join(th.get_text(" ", strip=True).lower() for th in first.find_all("th")) if first else ""
        return "opponent" in heads and ("res" in heads or "result" in heads) and "method" in heads

    heading = next((h for h in soup.find_all(["h2", "h3"])
                    if "mixed martial arts record" in h.get_text(" ", strip=True).lower()
                    and "amateur" not in h.get_text(" ", strip=True).lower()), None)
    if heading:
        section = None
        for el in heading.find_all_next(["h2", "h3", "h4", "table"]):
            if el.name == "h2" and el is not heading:
                break
            if el.name in ("h3", "h4"):
                section = el.get_text(" ", strip=True).lower()
            elif "wikitable" in (el.get("class") or []) and is_record(el):
                if section and any(w in section for w in ("amateur", "exhibition")):
                    continue
                return el
    return next((t for t in soup.select("table.wikitable") if is_record(t)), None)


def parse_record(html: str) -> list[dict]:
    """Every professional fight in a Wikipedia page's MMA record table, newest first."""
    table = _record_table(BeautifulSoup(html, "html.parser"))
    if not table:
        return []
    rows = _rows(table)
    heads = [" ".join(c.get_text(" ", strip=True).lower().split()) for c in rows[0]]

    def col(*names: str) -> int | None:
        return next((i for i, h in enumerate(heads) if any(h.startswith(n) for n in names)), None)

    i_res, i_opp, i_method = col("res"), col("opponent"), col("method")
    i_event, i_date, i_round, i_time = col("event"), col("date"), col("round"), col("time")
    fights = []
    for row in rows[1:]:
        if i_res is None or i_opp is None or len(row) <= max(i_res, i_opp):
            continue
        res = RESULTS.get(row[i_res].get_text(" ", strip=True).lower())
        if not res:
            continue
        opp = row[i_opp]
        link = opp.find("a", href=True)
        href = link["href"] if link and "redlink" not in link.get("href", "") else None
        if href and href.startswith("/wiki/"):
            href = "https://en.wikipedia.org" + href
        text = lambda i: " ".join(row[i].get_text(" ", strip=True).split()) if i is not None and i < len(row) else ""
        fights.append({
            "res": res,
            "opp": re.sub(r"\s*\[.*?\]", "", text(i_opp)),
            "opp_wiki": href if href and "/wiki/" in href else None,
            "method": re.sub(r"\s*\[.*?\]", "", text(i_method)),
            "event": re.sub(r"\s*\[.*?\]", "", text(i_event)),
            "date": _date(row[i_date]) if i_date is not None and i_date < len(row) else None,
            "round": text(i_round),
            "time": text(i_time),
        })
    return fights


def _record_key(record: str | None) -> tuple[int, ...]:
    """'21–5' -> (21, 5, 0, 0); '21–5–1 (1 NC)' -> (21, 5, 1, 1): compares records written differently."""
    record = record or ""
    nc = re.search(r"(\d+)\s*NC", record)
    main = [int(n) for n in re.findall(r"\d+", re.sub(r"\(.*?\)", "", record))][:3]
    return (*main, *[0] * (3 - len(main)), int(nc.group(1)) if nc else 0)


def _tally(fights: list[dict]) -> tuple[int, ...]:
    count = {r: sum(1 for f in fights if f["res"] == r) for r in ("W", "L", "D", "NC")}
    return count["W"], count["L"], count["D"], count["NC"]


def _due(entry: dict | None, fighter: dict) -> bool:
    try:
        age = (date.today() - date.fromisoformat(entry["checked"])).days if entry else None
    except (KeyError, TypeError, ValueError):
        return True   # no usable "checked" date (a hand edit or a partial write): fetch again
    if not entry or not entry.get("fights"):
        return age is None or age >= 7
    if _record_key(fighter.get("record")) not in ((0, 0, 0, 0), _tally(entry["fights"])):
        return True  # the rankings show a fight the cached record doesn't have yet
    return age >= REFRESH_DAYS


def update_fights(ranked: list[dict], cache: dict, fetch, log=print, pause: float = 0.5, limit: int = 400) -> int:
    """Read the Wikipedia pages of ranked fighters whose records are missing or out of date."""
    read = 0
    for f in ranked:
        if read >= limit or not f.get("wiki") or not _due(cache.get(f["id"]), f):
            continue
        try:
            fights = parse_record(fetch(_render_url(f["wiki"])))
        except Exception as exc:  # one bad page shouldn't stop the update
            log(f"    fights: {f['name']}: {exc}")
            continue
        cache[f["id"]] = {"checked": today(), "wiki": f["wiki"], "fights": fights}
        read += 1
        if not fights:
            log(f"    fights: {f['name']}: no record table found")
        time.sleep(pause)
    return read


def site_fights(ranked: list[dict], cache: dict) -> dict:
    """What the Fight Web page loads. Opponents are ranked fighter ids where they're ranked
    (matched by Wikipedia link, then by name), otherwise '~' + a slug, named in "others"."""
    by_wiki = {_wiki_title(f.get("wiki")): f["id"] for f in ranked if f.get("wiki")}
    by_slug = {slugify(f["name"]): f["id"] for f in ranked}
    out: dict[str, list] = {}
    others: dict[str, str] = {}
    for f in ranked:
        entry = cache.get(f["id"])
        if not entry or not entry.get("fights"):
            continue
        rows = []
        for x in entry["fights"]:
            opp = by_wiki.get(_wiki_title(x.get("opp_wiki"))) or by_slug.get(slugify(x["opp"]))
            if not opp:
                opp = "~" + (slugify(_wiki_title(x.get("opp_wiki")) or x["opp"]) or "unknown")
                others.setdefault(opp, x["opp"])
            if opp == f["id"]:
                continue
            rows.append([x["res"], opp, x["method"], x["event"], x.get("date") or ""])
        out[f["id"]] = rows
    return {"fights": out, "others": others}


def ranked_fighters(snapshot: dict) -> list[dict]:
    return list({e["id"]: e for es in snapshot["divisions"].values() for e in es}.values())


def main() -> int:
    from .rankings import _get
    snapshot = read_json(RANKINGS_PATH, None)
    ranked = ranked_fighters(snapshot)
    cache = read_json(FIGHTS_PATH, {})
    n = update_fights(ranked, cache, _get)
    write_json(FIGHTS_PATH, cache)
    data = site_fights(ranked, cache)
    from .contract import check_fights
    if problems := check_fights(data):
        raise SystemExit("fights.json is not in the shape the Fight Web reads:\n  " + "\n  ".join(problems))
    write_json(SITE_FIGHTS_PATH, data, compact=True)
    print(f"[fights] read {n} Wikipedia pages; records for {len(data['fights'])}/{len(ranked)} ranked fighters")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
