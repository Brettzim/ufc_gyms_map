"""Weekly snapshots of the map, for the site's History tab.

Each run saves the map as it stands into site/data/history/<monday>.json, one file per week
(a later run in the same week replaces that week's file), and lists the weeks in index.json.
A snapshot holds only what the map needs: each gym's place and its fighters, each ranked
fighter's divisions and ranks, and the nationality counts behind the heat map.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from .common import read_json, write_json

HISTORY_SITE_DIR = Path(__file__).resolve().parent.parent / "site" / "data" / "history"


def week_of(day: date) -> str:
    """The Monday that starts `day`'s week, e.g. "2026-11-30"."""
    return (day - timedelta(days=day.weekday())).isoformat()


def snapshot(atlas: dict, week: str) -> dict:
    ranks: dict[str, list] = {}
    for d in atlas["divisions"]:
        for r in d["ranks"]:
            ranks.setdefault(r["f"], []).append([d["id"], r["r"]])
    gyms = {
        gid: {**{k: g[k] for k in ("name", "city", "country", "cc", "lat", "lon") if g.get(k) is not None}, "f": []}
        for gid, g in atlas["gyms"].items()
    }
    fighters = {}
    for fid, f in atlas["fighters"].items():
        fighters[fid] = {k: v for k, v in {"name": f["name"], "cc": f.get("cc"), "d": ranks.get(fid)}.items() if v}
        if f.get("gym") in gyms:
            gyms[f["gym"]]["f"].append(fid)
    return {
        "week": week,
        "released": atlas["meta"].get("released"),
        "counts": atlas["meta"]["counts"],
        "gyms": gyms,
        "fighters": fighters,
        "nat": {n["iso"]: n["n"] for n in atlas["nationalities"].values() if n.get("iso")},
    }


def save_week(atlas: dict, day: date | None = None, directory: Path = HISTORY_SITE_DIR) -> bool:
    """Write this week's snapshot and refresh the index. Returns True if anything changed."""
    week = week_of(day or date.today())
    snap = snapshot(atlas, week)
    path = directory / f"{week}.json"
    old = read_json(path, None)
    changed = old != snap
    if changed:
        write_json(path, snap, compact=True)
    index = [
        {"week": s["week"], "released": s.get("released"), **s["counts"]}
        for s in (read_json(p, None) for p in sorted(directory.glob("????-??-??.json")))
        if s
    ]
    if read_json(directory / "index.json", None) != index:
        write_json(directory / "index.json", index, compact=True)
        changed = True
    return changed
