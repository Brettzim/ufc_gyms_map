"""Gym research by a Claude Code session on the owner's subscription (no API calls).

gym-research.md is the whole procedure. The commands it uses:

    python -m pipeline.session queue [--limit 15] [--all] [--only NAME ...]
        -> research/brief.md    the fighters to research and the known gyms
        -> research/queue.json  the same fighters, for `apply`
        -> research/before.json the fighters' records before this research, for `review`
    python -m pipeline.session apply research/findings.json
        -> checks each finding and stores it in data/
    python -m pipeline.session review
        -> research/review.csv  each queued fighter's new gym next to the one before
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from .common import FIGHTERS_PATH, GYMS_PATH, OVERRIDES_PATH, RANKINGS_PATH, read_json, write_json
from .geo import Geocoder
from .research import ANSWER_SCHEMA, Finding, _norm_url, apply_finding, fighter_prompt, known_gyms_block
from .update import research_queue

OUT_DIR = Path(__file__).resolve().parent.parent / "research"
WEEKLY_LIMIT = 15


def write_brief(queue: list[dict], gyms: dict, overrides: dict, out: Path = OUT_DIR) -> None:
    out.mkdir(exist_ok=True)
    parts = [
        "# Gym research brief", "",
        "Research each fighter below following gym-research.md (its rules and answer format), and write "
        "the answers to `research/findings.json`.", "",
        f"## Fighters ({len(queue)})", "",
    ]
    for f in queue:
        parts += [f"### `{f['id']}`", "", "```", fighter_prompt(f), "```", ""]
    parts += ["## Known gyms", "", "```", known_gyms_block(gyms, overrides), "```", ""]
    (out / "brief.md").write_text("\n".join(parts), encoding="utf-8")
    write_json(out / "queue.json", queue)


def check(d: dict) -> list[str]:
    """What is wrong with one finding (empty if nothing)."""
    problems = [f"missing {k}" for k in ANSWER_SCHEMA["required"] if k not in d]
    for k, spec in ANSWER_SCHEMA["properties"].items():
        if k in d and "enum" in spec and d[k] not in spec["enum"]:
            problems.append(f"{k} must be one of {spec['enum']}")
    if d.get("status") == "found" and not (d.get("gym_name") and d.get("city") and d.get("country")):
        problems.append("a found gym needs gym_name, city and country")
    return problems


def apply_findings(findings: list, queue: list[dict], fighters: dict, gyms: dict, geocoder, log=print) -> list[str]:
    """Store the valid findings; return a line for each one that was rejected."""
    names = {f["id"]: f["name"] for f in queue}
    rejected = []
    for d in findings:
        fid = d.get("fighter_id") if isinstance(d, dict) else None
        problems = ["not in research/queue.json"] if fid not in names else check(d)
        if problems:
            rejected.append(f"{fid or d!r}: {'; '.join(problems)}")
            continue
        urls = [s.get("url", "") for s in d.get("sources", [])] + [d.get("tapology_url") or ""]
        finding = Finding(fid, names[fid], {k: v for k, v in d.items() if k != "fighter_id"},
                          seen_urls={_norm_url(u) for u in urls if u})
        apply_finding(finding, fighters, gyms, geocoder, log=log)
    return rejected


def _gym_label(gid: str | None, gyms: dict) -> str:
    g = gyms.get(gid or "")
    return f"{g['name']} ({g['city']}, {g.get('country', '')})" if g else ""


def write_review(queue: list[dict], before: dict, fighters: dict, gyms: dict, overrides: dict,
                 out: Path = OUT_DIR) -> tuple[int, int]:
    """research/review.csv: one row per queued fighter, those who moved gym first. Returns (rows, moved)."""
    old_fighters, old_gyms = before.get("fighters", {}), before.get("gyms", {})
    manual = overrides.get("fighters") or {}
    rows = []
    for f in queue:
        fid = f["id"]
        new, old = fighters.get(fid) or {}, old_fighters.get(fid) or {}
        patch = manual.get(fid)
        rows.append({
            "Fighter": f["name"],
            "Ranked": "; ".join(f.get("ranked_as", [])),
            "Gym now": _gym_label(new.get("gym"), gyms) or f"({new.get('status', 'not researched')})",
            "Confidence": new.get("confidence", ""),
            "Gym before": _gym_label(old.get("gym"), old_gyms),
            "Moved": "YES" if new.get("gym") != old.get("gym") else "",
            "Manual fix shown on the site": (_gym_label(patch.get("gym"), gyms) or "yes") if isinstance(patch, dict) else "",
            "Also trains at": "; ".join(new.get("also_trains_at") or []),
            "As of": new.get("as_of") or "",
            "Researched": new.get("researched_at") or "",
            "Evidence": new.get("evidence", ""),
            "Sources": " | ".join(s.get("url", "") for s in new.get("sources") or []),
        })
    rows.sort(key=lambda r: (r["Moved"] != "YES", r["Fighter"]))
    out.mkdir(exist_ok=True)
    with open(out / "review.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["Fighter"])
        w.writeheader()
        w.writerows(rows)
    return len(rows), sum(r["Moved"] == "YES" for r in rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("queue", help="write the research brief for the fighters due for research")
    q.add_argument("--limit", type=int, default=None,
                   help=f"most fighters this run (default {WEEKLY_LIMIT}; no limit with --all or --only)")
    q.add_argument("--all", action="store_true", help="every ranked fighter (a full re-run)")
    q.add_argument("--only", nargs="*", default=[], help="research these fighters (names) instead")
    a = sub.add_parser("apply", help="check and store the session's findings")
    a.add_argument("findings", type=Path)
    sub.add_parser("review", help="write research/review.csv comparing the queued fighters before and after")
    args = ap.parse_args(argv)

    fighters, gyms = read_json(FIGHTERS_PATH, {}), read_json(GYMS_PATH, {})
    overrides = read_json(OVERRIDES_PATH, {})
    if args.cmd == "queue":
        snapshot = read_json(RANKINGS_PATH, None)
        only = list(args.only)
        if args.all:
            only = list({e["id"]: e["name"] for es in snapshot["divisions"].values() for e in es}.values())
        limit = args.limit or (10_000 if only else WEEKLY_LIMIT)
        queue = research_queue(snapshot, fighters, gyms, overrides, only)
        write_brief(queue[:limit], gyms, overrides)
        write_json(OUT_DIR / "before.json", {"fighters": fighters, "gyms": gyms})
        print(f"[session] {min(len(queue), limit)} fighter(s) to research ({len(queue)} due); see research/brief.md")
        return 0

    queue = read_json(OUT_DIR / "queue.json", [])
    if args.cmd == "review":
        rows, moved = write_review(queue, read_json(OUT_DIR / "before.json", {}), fighters, gyms, overrides)
        print(f"[session] research/review.csv: {rows} fighter(s), {moved} moved gym")
        return 0

    findings = json.loads(args.findings.read_text(encoding="utf-8"))
    geocoder = Geocoder()
    rejected = apply_findings(findings if isinstance(findings, list) else [], queue, fighters, gyms, geocoder)
    geocoder.save()
    write_json(FIGHTERS_PATH, fighters)
    write_json(GYMS_PATH, gyms)
    print(f"[session] stored {len(findings) - len(rejected)} finding(s); {len(rejected)} rejected")
    for line in rejected:
        print(f"    ! {line}")
    missing = {f["id"] for f in queue} - {d.get("fighter_id") for d in findings if isinstance(d, dict)}
    if missing:
        print(f"    (no finding for: {', '.join(sorted(missing))})")
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
