"""Run the whole pipeline: rankings -> change detection -> fight records -> addresses -> site data.

    python -m pipeline.update               # normal run (what the GitHub workflow does)
    python -m pipeline.update --skip-fetch  # rebuild the site data from what is already stored

It makes no AI calls. Gym research is done by a Claude Code session following gym-research.md,
which writes research/fighter_gyms_YYYYMM.csv; this run stores the rows of the newest such file.
"""

from __future__ import annotations

import argparse
import os
import sys

from .build import build_atlas, check_overrides, diff_rankings, record_release
from .common import (
    ATLAS_PATH, CHANGES_PATH, TAPOLOGY_PATH, FIGHTERS_PATH, GYMS_PATH, HISTORY_DIR, OVERRIDES_PATH,
    RANKINGS_PATH, read_json, today, write_json,
)
from .geo import Geocoder
from .gym_csv import apply_file, latest_file
from .history import save_month
from .pages import write_pages
from .rankings import _get, fetch_rankings
from .sheet import write_sheet_data
from .contract import check_atlas, check_fights
from .fights import FIGHTS_PATH, SITE_FIGHTS_PATH, ranked_fighters, site_fights, update_fights
from .tapology import other_language_links, update_links, wikidata_links


def accept_snapshot(prev: dict | None, new: dict) -> bool:
    """Guard against flip-flopping between a fresh ufc.com list and a lagging Wikipedia one."""
    if prev is None:
        return True
    if new["fingerprint"] == prev.get("fingerprint"):
        return False
    if new["source"] == "wikipedia" and prev.get("source") == "ufc.com":
        return (new.get("released") or "") > (prev.get("released") or "")
    return True


def refresh_rankings(source: str, prev: dict | None, changes: list) -> tuple[dict, list, str | None]:
    """Fetch the current rankings and store them if they changed. Returns (snapshot, changes, message)."""
    snapshot = fetch_rankings(source)
    if not accept_snapshot(prev, snapshot):
        prev["checked_at"] = today()
        return prev, changes, None
    items = diff_rankings(prev, snapshot)
    changes = record_release(changes, snapshot, items, bootstrap=prev is None)
    write_json(RANKINGS_PATH, snapshot)
    write_json(HISTORY_DIR / f"{snapshot.get('released') or today()}-{snapshot['fingerprint']}.json", snapshot)
    write_json(CHANGES_PATH, changes)
    return snapshot, changes, f"New rankings detected (released {snapshot.get('released')}, {len(items)} changes)"


def store_research(snapshot: dict, fighters: dict, gyms: dict, summary: list[str]) -> None:
    """Store the rows of the newest research/fighter_gyms_YYYYMM.csv (gym-research.md)."""
    path = latest_file()
    if path is None:
        print("[research] no research/fighter_gyms_YYYYMM.csv yet (see gym-research.md)")
        return
    names = {e["id"]: e["name"] for es in snapshot["divisions"].values() for e in es}
    geocoder = Geocoder()
    stored, unchanged, rejected = apply_file(path, names, fighters, gyms, geocoder)
    geocoder.save()
    if stored:
        write_json(FIGHTERS_PATH, fighters)
        write_json(GYMS_PATH, gyms)
    rows = stored + unchanged + len(rejected)
    missing = len(set(names) - {fid for fid, r in fighters.items() if (r.get("research_row") or "").startswith(path.name)})
    line = (f"Gym research ({path.name}): {rows} row(s), {stored} stored now, {unchanged} already stored, "
            f"{len(rejected)} rejected; {missing} ranked fighter(s) without a row")
    print(f"[research] {line}")
    for r in rejected:
        print(f"    ! rejected {r}")
    summary.append(line)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["auto", "ufc", "wikipedia"], default="auto")
    ap.add_argument("--skip-fetch", action="store_true", help="reuse data/rankings/latest.json")
    args = ap.parse_args(argv)

    fighters = read_json(FIGHTERS_PATH, {})
    gyms = read_json(GYMS_PATH, {})
    overrides = read_json(OVERRIDES_PATH, {})
    if problems := check_overrides(overrides, gyms):
        raise SystemExit("data/overrides.json needs fixing:\n  " + "\n  ".join(problems))
    changes = read_json(CHANGES_PATH, [])
    prev = read_json(RANKINGS_PATH, None)
    summary: list[str] = []

    # 1. Rankings ---------------------------------------------------------------
    if args.skip_fetch and prev:
        snapshot = prev
    else:
        print("[rankings] fetching")
        snapshot, changes, msg = refresh_rankings(args.source, prev, changes)
        print(f"[rankings] {msg or 'no change since last run'}")
        if msg:
            summary.append(msg)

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
    site_fight_data = site_fights(ranked_fighters(snapshot), fight_cache)
    if problems := check_fights(site_fight_data):
        raise SystemExit("fights.json is not in the shape the Fight Web reads:\n  " + "\n  ".join(problems))
    write_json(SITE_FIGHTS_PATH, site_fight_data, compact=True)

    # 2. Gym research: a Claude Code session writes the month's CSV (gym-research.md); store it --
    store_research(snapshot, fighters, gyms, summary)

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
    if problems := check_atlas(atlas):
        raise SystemExit("atlas.json is not in the shape the site reads:\n  " + "\n  ".join(problems))
    old = read_json(ATLAS_PATH, None)
    print(f"[sheet] {write_sheet_data(old, atlas, fighters, gyms)} gym change(s) logged")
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
