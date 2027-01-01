"""Data for the owner's Google Sheet, which shows the research as a database.

Every update writes three tables to site/data/sheet/. The sheet loads them from the live site by
itself (IMPORTDATA), so its "All fighters", "Gyms" and "Gym changes" tabs always match the map.
The sheet never feeds the site: the owner's notes in it reach the site only through the monthly
research (gym-research.md).
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from .common import DATA_DIR, SITE_DATA_DIR, read_json, today, write_json

LOG_PATH = DATA_DIR / "gym_changes.json"    # every gym change since December 2026, oldest first
OUT_DIR = SITE_DATA_DIR / "sheet"

FIGHTERS = ["Fighter", "Gym", "Confidence", "Newest source", "City", "Country", "Address", "Evidence",
            "Also trains at", "Sources", "Researched on"]
GYMS = ["Gym", "City", "Country", "Address", "Number of fighters", "Fighters", "To check"]
CHANGES = ["Date", "Fighter", "Gym before", "City before", "Gym now", "City now", "Confidence",
           "Newest source", "Evidence", "Sources"]


def text(value) -> str:
    """One line of plain text that a spreadsheet can't read as a formula."""
    return " ".join(str(value or "").split()).lstrip("=+-@ ")


def links(sources: list[dict] | None) -> str:
    return "  ".join(s["url"] for s in sources or [] if s.get("url"))


def gym_changes(old: dict | None, atlas: dict, fighters: dict) -> list[dict]:
    """The fighters whose gym differs between two versions of the site data."""
    if not old:
        return []
    out = []
    for fid, f in sorted(atlas["fighters"].items()):
        was = old["fighters"].get(fid)
        if was is None or was.get("gym") == f.get("gym"):
            continue
        a, b = old["gyms"].get(was.get("gym") or "") or {}, atlas["gyms"].get(f.get("gym") or "") or {}
        r = fighters.get(fid) or {}
        out.append({"date": today(), "id": fid, "fighter": f["name"],
                    "gym_before": a.get("name", ""), "city_before": a.get("city", ""),
                    "gym_now": b.get("name", ""), "city_now": b.get("city", ""),
                    "confidence": r.get("confidence") or "", "as_of": r.get("as_of") or "",
                    "evidence": r.get("evidence") or "", "sources": links(r.get("sources"))})
    return out


def change_rows(log: list[dict]) -> list[list]:
    """Newest first."""
    keys = ("date", "fighter", "gym_before", "city_before", "gym_now", "city_now", "confidence", "as_of", "evidence", "sources")
    return [[c.get(k) for k in keys] for c in sorted(log, key=lambda c: c["date"], reverse=True)]


def fighter_rows(atlas: dict, fighters: dict) -> list[list]:
    rows = []
    for fid, f in atlas["fighters"].items():
        g, r = atlas["gyms"].get(f.get("gym") or "") or {}, fighters.get(fid) or {}
        rows.append([f["name"], g.get("name"), r.get("confidence"), r.get("as_of"), g.get("city"), g.get("country"),
                     g.get("address"), r.get("evidence"), "; ".join(r.get("also_trains_at") or []),
                     links(r.get("sources")), r.get("researched_at")])
    return sorted(rows, key=lambda r: r[0])


def gym_rows(atlas: dict, gyms: dict) -> list[list]:
    """Every gym on the map, those with something to check first."""
    rows = []
    for gid, g in atlas["gyms"].items():
        names = sorted(f["name"] for f in atlas["fighters"].values() if f.get("gym") == gid)
        stored = gyms.get(gid) or {}
        problems = [] if g.get("address") else ["No address: the pin is in the city centre"]
        if g.get("address") and stored.get("precision") not in ("exact", "manual"):
            problems.append("The pin is approximate")
        if stored.get("to_check"):
            problems.append(stored["to_check"])
        rows.append([g["name"], g.get("city"), g.get("country"), g.get("address"), len(names),
                     ", ".join(names), ". ".join(problems)])
    return sorted(rows, key=lambda r: (not r[-1], r[0]))


def to_csv(header: list[str], rows: list[list]) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(header)
    w.writerows([[text(c) for c in r] for r in rows])
    return out.getvalue()


def write_sheet_data(old: dict | None, atlas: dict, fighters: dict, gyms: dict,
                     log_path: Path = LOG_PATH, out: Path = OUT_DIR) -> int:
    """Add new gym changes to the log and write the three tables. Returns how many gyms changed."""
    log = read_json(log_path, [])
    new = gym_changes(old, atlas, fighters)
    if new:
        log += new
        write_json(log_path, log)
    out.mkdir(parents=True, exist_ok=True)
    for name, header, rows in (("fighters", FIGHTERS, fighter_rows(atlas, fighters)),
                               ("gyms", GYMS, gym_rows(atlas, gyms)),
                               ("changes", CHANGES, change_rows(log))):
        (out / f"{name}.csv").write_text(to_csv(header, rows), encoding="utf-8", newline="")
    return len(new)
