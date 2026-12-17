"""Run the whole pipeline: rankings -> change detection -> fight records -> addresses -> site data.

    python -m pipeline.update               # normal run (what the GitHub workflow does)
    python -m pipeline.update --skip-fetch  # rebuild the site data from what is already stored

It makes no AI calls. Gym research is done by a Claude Code session following gym-research.md;
this run only reports how many fighters are due for it.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date

from .build import build_atlas, diff_rankings, record_release
from .common import (
    ATLAS_PATH, CHANGES_PATH, TAPOLOGY_PATH, DIVISIONS, FIGHTERS_PATH, GYMS_PATH, HISTORY_DIR, OVERRIDES_PATH,
    P4P_IDS, RANKINGS_PATH, read_json, slugify, today, write_json,
)
from .history import save_month
from .pages import write_pages
from .rankings import _get, fetch_rankings, rank_num
from .fights import FIGHTS_PATH, SITE_FIGHTS_PATH, ranked_fighters, site_fights, update_fights
from .tapology import other_language_links, update_links, wikidata_links

REFRESH_DAYS = int(os.environ.get("GYM_REFRESH_DAYS", "120"))   # re-verify research findings this often
RETRY_NOT_FOUND_DAYS = 21
DIV_NAMES = {d["id"]: d["name"] for d in DIVISIONS} | P4P_IDS


def _age_days(iso: str | None) -> int:
    if not iso:
        return 10_000
    try:
        return (date.today() - date.fromisoformat(iso[:10])).days
    except ValueError:
        return 10_000


def accept_snapshot(prev: dict | None, new: dict) -> bool:
    """Guard against flip-flopping between a fresh ufc.com list and a lagging Wikipedia one."""
    if prev is None:
        return True
    if new["fingerprint"] == prev.get("fingerprint"):
        return False
    if new["source"] == "wikipedia" and prev.get("source") == "ufc.com":
        return (new.get("released") or "") > (prev.get("released") or "")
    return True


def research_queue(snapshot: dict, fighters: dict, gyms: dict, overrides: dict, only: list[str]) -> list[dict]:
    entries: dict[str, dict] = {}
    for div, ranked in snapshot["divisions"].items():
        for e in ranked:
            item = entries.setdefault(e["id"], {**e, "ranked_as": [], "best": 99})
            label = f"{DIV_NAMES.get(div, div)} {'champion' if e['rank'] == 'C' else '#' + e['rank']}"
            item["ranked_as"].append(label)
            if not div.endswith("p4p"):
                item["best"] = min(item["best"], rank_num(e["rank"]))

    manual = set((overrides.get("fighters") or {}).keys())
    wanted = {slugify(n) for n in only}
    queue = []
    for fid, item in entries.items():
        rec = fighters.get(fid)
        if wanted:
            if fid not in wanted:
                continue
            priority = 0
        elif fid in manual:
            continue
        elif rec is None or (rec.get("gym") and rec["gym"] not in gyms):
            priority = 0                                    # new to the rankings
        elif rec.get("method") == "legacy":
            if _age_days(rec.get("last_attempt")) < RETRY_NOT_FOUND_DAYS:
                continue                                    # recently tried, inconclusive
            priority = 2                                    # old Grok data, never verified
        elif rec.get("status") != "found" and _age_days(rec.get("researched_at")) >= RETRY_NOT_FOUND_DAYS:
            priority = 1
        elif _age_days(rec.get("researched_at")) >= REFRESH_DAYS:
            priority = 3
        else:
            continue
        if rec and rec.get("gym") in gyms:
            item["previous_gym"] = f"{gyms[rec['gym']]['name']}, {gyms[rec['gym']]['city']}"
            item["previous_date"] = rec.get("as_of") or rec.get("researched_at")
        queue.append((priority, item["best"], _age_days(rec.get("researched_at")) * -1 if rec else 0, item))
    queue.sort(key=lambda q: q[:3])
    return [q[3] for q in queue]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["auto", "ufc", "wikipedia"], default="auto")
    ap.add_argument("--skip-fetch", action="store_true", help="reuse data/rankings/latest.json")
    args = ap.parse_args(argv)

    fighters = read_json(FIGHTERS_PATH, {})
    gyms = read_json(GYMS_PATH, {})
    overrides = read_json(OVERRIDES_PATH, {})
    changes = read_json(CHANGES_PATH, [])
    prev = read_json(RANKINGS_PATH, None)
    summary: list[str] = []

    # 1. Rankings ---------------------------------------------------------------
    if args.skip_fetch and prev:
        snapshot = prev
    else:
        print("[rankings] fetching")
        snapshot = fetch_rankings(args.source)
        if accept_snapshot(prev, snapshot):
            items = diff_rankings(prev, snapshot)
            changes = record_release(changes, snapshot, items, bootstrap=prev is None)
            write_json(RANKINGS_PATH, snapshot)
            write_json(HISTORY_DIR / f"{snapshot.get('released') or today()}-{snapshot['fingerprint']}.json", snapshot)
            write_json(CHANGES_PATH, changes)
            msg = f"New rankings detected (released {snapshot.get('released')}, {len(items)} changes)"
            print(f"[rankings] {msg}")
            summary.append(msg)
        else:
            print("[rankings] no change since last run")
            snapshot = prev
            snapshot["checked_at"] = today()

    # Tapology profile links (Wikidata's Tapology ID, then Wikipedia pages in any language) ---
    tapology = read_json(TAPOLOGY_PATH, {})
    if not args.skip_fetch:
        ranked = list({e["id"]: e for es in snapshot["divisions"].values() for e in es}.values())
        n = wikidata_links(ranked, tapology, _get)
        n += update_links(ranked, tapology, _get)
        n += other_language_links(ranked, tapology, _get)
        write_json(TAPOLOGY_PATH, tapology)
        print(f"[tapology] {sum(1 for v in tapology.values() if v.get('url'))} profile links known (+{n} this run)")

    # Fight records for the Fight Web (each ranked fighter's Wikipedia record table) ---------
    fight_cache = read_json(FIGHTS_PATH, {})
    if not args.skip_fetch:
        n = update_fights(ranked_fighters(snapshot), fight_cache, _get)
        write_json(FIGHTS_PATH, fight_cache)
        print(f"[fights] read {n} fight records from Wikipedia")
    write_json(SITE_FIGHTS_PATH, site_fights(ranked_fighters(snapshot), fight_cache), compact=True)

    # 2. Research is done by a Claude Code session (gym-research.md): just report who is due --
    due = research_queue(snapshot, fighters, gyms, overrides, [])
    print(f"[research] {len(due)} fighter(s) due for research (see gym-research.md)")
    if due:
        summary.append(f"{len(due)} fighter(s) due for gym research")

    # Street addresses + exact positions for gyms on the map (OpenStreetMap, free) ----------
    if not args.skip_fetch:
        from .address import Nominatim, update_addresses
        ranked_ids = {e["id"] for es in snapshot["divisions"].values() for e in es}
        manual = {fid: p.get("gym") for fid, p in (overrides.get("fighters") or {}).items() if isinstance(p, dict)}
        wanted = {manual.get(fid) or (fighters.get(fid) or {}).get("gym") for fid in ranked_ids} & set(gyms)
        found = update_addresses(gyms, wanted, Nominatim())
        write_json(GYMS_PATH, gyms)
        have = sum(1 for gid in wanted if gyms[gid].get("address"))
        line = f"Gym addresses: {have}/{len(wanted)} known (+{found} this run)"
        print(f"[address] {line}")
        summary.append(line)

    # 3. Site data --------------------------------------------------------------
    atlas = build_atlas(snapshot, fighters, gyms, overrides, tapology=tapology)
    old = read_json(ATLAS_PATH, None)
    if old and {**old, "meta": {**old["meta"], "generated_at": None}} == {**atlas, "meta": {**atlas["meta"], "generated_at": None}}:
        print("[site] data unchanged")  # keep the old timestamp so nothing gets committed
    else:
        write_json(ATLAS_PATH, atlas, compact=True)
    if save_month(atlas):
        print("[history] saved this month's map")
    print(f"[pages] {write_pages(atlas)} gym and fighter pages and sitemap.xml written")
    c = atlas["meta"]["counts"]
    line = f"Site data: {c['placed']}/{c['fighters']} fighters placed at {c['gyms']} gyms in {c['countries']} countries"
    print(f"[site] {line}")
    summary.append(line)

    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("### Data update\n\n" + "\n".join(f"- {s}" for s in summary) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
