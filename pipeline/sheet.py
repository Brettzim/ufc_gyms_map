"""The owner's Google Sheet: rows for its tabs, and putting a fighter's published gym back.

The sheet is where the owner reviews each run and leaves notes (gym-research.md, gym-review.md). It
never feeds the site directly: only an approved research CSV on `main` does. This module makes no
Google calls; a Claude session copies what it prints or writes into the sheet.

    python -m pipeline.sheet changes        the run's gym changes, as rows for the "Gym changes" tab
    python -m pipeline.sheet keep ID …      put these fighters' published gym back in the newest CSV
    python -m pipeline.sheet build OUT.xlsx the "All fighters" and "Gyms" tabs as published now
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .common import ATLAS_PATH, FIGHTERS_PATH, GYMS_PATH, read_json
from .gym_csv import latest_file, read_file, to_row, write_file
from .session import OUT_DIR

CHANGES = ["Fighter", "Gym on the site now", "Gym from this run", "City", "Confidence", "Suggestion",
           "Reason", "Your decision", "Evidence", "Also trains at", "Newest source", "Address", "Sources"]
FIGHTERS = ["Fighter", "Gym", "Confidence", "Newest source", "City", "Country", "Address", "Evidence",
            "Also trains at", "Sources"]
GYMS = ["Gym", "City", "Country", "Address", "Fighters", "To check"]


def text(value) -> str:
    """A cell that Google Sheets keeps as plain text. Without the apostrophe it would read web text
    starting with "=" as a formula, which could send data out, and "2026-11" as a date."""
    value = str(value or "")
    return f"'{value}" if value else ""


def _name(gid: str | None, gyms: dict) -> str:
    return (gyms.get(gid or "") or {}).get("name", "")


def _links(sources: list[dict] | None) -> str:
    return "\n".join(s["url"] for s in sources or [] if s.get("url"))


def change_rows(queue: list[dict], before: dict, fighters: dict, gyms: dict) -> list[list[str]]:
    """One row per fighter whose gym differs from the published one. "Suggestion" and "Reason" are
    left empty for the run to fill in, and "Your decision" for the owner."""
    rows = []
    for f in queue:
        new, old = fighters.get(f["id"]) or {}, (before.get("fighters") or {}).get(f["id"]) or {}
        if new.get("gym") == old.get("gym"):
            continue
        g = gyms.get(new.get("gym") or "") or {}
        rows.append([text(v) for v in (
            f["name"], _name(old.get("gym"), before.get("gyms") or {}), g.get("name") or "(no gym found)", g.get("city"),
            new.get("confidence"), "", "", "", new.get("evidence"), "; ".join(new.get("also_trains_at") or []),
            new.get("as_of"), g.get("address"), _links(new.get("sources")))])
    return sorted(rows)


def published_row(fid: str, fighters: dict, gyms: dict) -> dict:
    """The CSV row that says what is published for this fighter now."""
    rec = fighters.get(fid) or {}
    g = gyms.get(rec.get("gym") or "")
    if not g:
        raise SystemExit(f"{fid}: no published gym to keep")
    exact = g.get("precision") in ("exact", "manual")
    return to_row({
        "fighter_id": fid, "status": "found", "gym_name": g["name"], "known_gym_id": rec["gym"],
        "address": g.get("address") or "", "city": g["city"], "region": g.get("region") or "",
        "country": g.get("country") or "", "latitude": g["lat"], "longitude": g["lon"],
        "coordinate_precision": "exact" if exact else "city", "also_trains_at": rec.get("also_trains_at"),
        "confidence": rec.get("confidence") or "low", "as_of": rec.get("as_of") or "",
        "evidence": rec.get("evidence") or "", "sources": rec.get("sources"),
        "previous_gym_status": "still_current", "tapology_url": rec.get("tapology") or "",
    }, rec["name"])


def keep(path: Path, ids: list[str], fighters: dict, gyms: dict) -> None:
    """Replace these fighters' rows in the research file with what is published for them."""
    rows = [to_row(d, d.get("fighter_name") or d["fighter_id"]) for d in read_file(path)]
    missing = set(ids) - {r["fighter_id"] for r in rows}
    if missing:
        raise SystemExit(f"not in {path.name}: {', '.join(sorted(missing))}")
    write_file(path, [published_row(r["fighter_id"], fighters, gyms) if r["fighter_id"] in ids else r for r in rows])


def fighter_rows(atlas: dict, fighters: dict) -> list[list[str]]:
    rows = []
    for fid, f in atlas["fighters"].items():
        g, r = atlas["gyms"].get(f.get("gym") or "") or {}, fighters.get(fid) or {}
        rows.append([f["name"], g.get("name", ""), r.get("confidence") or "", r.get("as_of") or "", g.get("city", ""),
                     g.get("country", ""), g.get("address", ""), r.get("evidence") or "",
                     "; ".join(r.get("also_trains_at") or []), _links(r.get("sources"))])
    return sorted(rows)


def gym_rows(atlas: dict, gyms: dict, to_check: dict | None = None) -> list[list[str]]:
    """Every gym on the map, those with something to check first. `to_check` adds notes by gym id."""
    rows = []
    for gid, g in atlas["gyms"].items():
        names = sorted(f["name"] for f in atlas["fighters"].values() if f.get("gym") == gid)
        problems = [] if g.get("address") else ["No address: the pin is in the city centre"]
        if g.get("address") and (gyms.get(gid) or {}).get("precision") not in ("exact", "manual"):
            problems.append("Pin is approximate")
        problems += [(to_check or {})[gid]] if (to_check or {}).get(gid) else []
        rows.append([g["name"], g.get("city", ""), g.get("country", ""), g.get("address", ""),
                     ", ".join(names), ". ".join(problems)])
    return sorted(rows, key=lambda r: (not r[-1], r))


def build(out: Path, atlas: dict, fighters: dict, gyms: dict, to_check: dict | None = None) -> None:
    from openpyxl import Workbook   # only needed here; not used by the site update
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    line = Border(bottom=Side(style="thin", color="E3E3E3"))
    for title, header, rows, widths in (
        ("All fighters", FIGHTERS, fighter_rows(atlas, fighters), (24, 32, 12, 14, 20, 18, 42, 70, 40, 60)),
        ("Gyms", GYMS, gym_rows(atlas, gyms, to_check), (36, 22, 18, 56, 56, 60)),
    ):
        ws = wb.create_sheet(title)
        for r in [header, *rows]:
            ws.append(r)
        for row in ws.iter_rows(min_row=2):
            for c in row:
                if c.value:
                    c.data_type = "s"   # text from the web is never a formula
                c.font, c.border = Font(name="Arial", size=10), line
                c.alignment = Alignment(vertical="top", wrap_text=True)
        for c in ws[1]:
            c.font, c.fill = Font(name="Arial", size=10, bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F2329")
            c.alignment = Alignment(vertical="center", wrap_text=True)
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes, ws.auto_filter.ref, ws.sheet_view.showGridLines = "B2", ws.dimensions, False
        if title == "All fighters":
            for v, bg, fg in (("high", "DDF3E4", "1B6B3A"), ("medium", "FFF1CC", "7A5600"), ("low", "FBDDDA", "9B2318")):
                ws.conditional_formatting.add(f"C2:C{ws.max_row}", CellIsRule(
                    operator="equal", formula=[f'"{v}"'], fill=PatternFill("solid", bgColor=bg, fgColor=bg), font=Font(color=fg)))
    wb.save(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("changes", help='print the rows for the "Gym changes" tab')
    k = sub.add_parser("keep", help="put fighters' published gym back in the newest research file")
    k.add_argument("ids", nargs="+")
    b = sub.add_parser("build", help='write the "All fighters" and "Gyms" tabs')
    b.add_argument("out", type=Path)
    b.add_argument("--to-check", type=Path, help="JSON file: gym id -> what to check")
    args = ap.parse_args(argv)
    fighters, gyms = read_json(FIGHTERS_PATH, {}), read_json(GYMS_PATH, {})
    if args.cmd == "changes":
        rows = change_rows(read_json(OUT_DIR / "queue.json", []), read_json(OUT_DIR / "before.json", {}), fighters, gyms)
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    elif args.cmd == "keep":
        path = latest_file()
        if path is None:
            raise SystemExit("no research file yet")
        keep(path, args.ids, fighters, gyms)
        print(f"[sheet] {path.name}: {len(args.ids)} fighter(s) keep their published gym")
    else:
        build(args.out, read_json(ATLAS_PATH, None), fighters, gyms, read_json(args.to_check, {}) if args.to_check else None)
        print(f"[sheet] wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
