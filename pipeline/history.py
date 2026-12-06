"""Monthly snapshots of the map, for the site's history picker (the clock button).

The first run of each month saves the map as it stands into site/data/history/<YYYY-MM>.json;
later runs that month leave it alone, so each month keeps its first update. index.json lists
the months. A snapshot holds only what the map needs: each gym's place, address and fighters, each
ranked fighter's divisions and ranks, and the nationality counts behind the heat map.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from .common import read_json, write_json

HISTORY_SITE_DIR = Path(__file__).resolve().parent.parent / "site" / "data" / "history"


def month_of(day: date) -> str:
    """The month `day` falls in, e.g. "2026-12"."""
    return day.strftime("%Y-%m")


def snapshot(atlas: dict, month: str) -> dict:
    ranks: dict[str, list] = {}
    for d in atlas["divisions"]:
        for r in d["ranks"]:
            ranks.setdefault(r["f"], []).append([d["id"], r["r"]])
    gyms = {
        gid: {**{k: g[k] for k in ("name", "address", "city", "region", "country", "cc", "lat", "lon") if g.get(k) is not None}, "f": []}
        for gid, g in atlas["gyms"].items()
    }
    fighters = {}
    for fid, f in atlas["fighters"].items():
        fighters[fid] = {k: v for k, v in {"name": f["name"], "cc": f.get("cc"), "d": ranks.get(fid)}.items() if v}
        if f.get("gym") in gyms:
            gyms[f["gym"]]["f"].append(fid)
    return {
        "month": month,
        "released": atlas["meta"].get("released"),
        "counts": atlas["meta"]["counts"],
        "gyms": gyms,
        "fighters": fighters,
        "nat": {n["iso"]: n["n"] for n in atlas["nationalities"].values() if n.get("iso")},
    }


def save_month(atlas: dict, day: date | None = None, directory: Path = HISTORY_SITE_DIR) -> bool:
    """Save this month's snapshot if the month has none yet, and refresh the index.
    Returns True if anything changed."""
    month = month_of(day or date.today())
    path = directory / f"{month}.json"
    changed = False
    if not path.exists():
        write_json(path, snapshot(atlas, month), compact=True)
        changed = True
    index = [
        {"month": s["month"], "released": s.get("released"), **s["counts"]}
        for s in (read_json(p, None) for p in sorted(directory.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9].json")))
        if s
    ]
    if read_json(directory / "index.json", None) != index:
        write_json(directory / "index.json", index, compact=True)
        changed = True
    return changed
