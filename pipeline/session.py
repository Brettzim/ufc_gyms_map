"""Gym research by a Claude Code session on the owner's subscription, instead of the API.

The weekly scheduled session (see docs/weekly-research.md) runs:

    python -m pipeline.session queue [--limit 15] [--only NAME ...]
        -> research/brief.md   the rules, the answer format, the known gyms and each fighter to research
        -> research/queue.json the same fighters, for `apply`
    python -m pipeline.session apply research/findings.json
        -> checks each finding the same way as the API pipeline and stores it in data/

A finding has the fields of the API pipeline's record_gym tool, plus "fighter_id". The one check
the API pipeline can do and this one can't: that each source URL really came back from a search.
Here the session vouches for its sources.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .common import FIGHTERS_PATH, GYMS_PATH, OVERRIDES_PATH, RANKINGS_PATH, read_json, write_json
from .geo import Geocoder
from .research import RECORD_TOOL, SYSTEM_RULES, Finding, _norm_url, apply_finding, fighter_prompt, known_gyms_block
from .update import research_queue

OUT_DIR = Path(__file__).resolve().parent.parent / "research"
MODEL_LABEL = "claude-code-session"
SCHEMA = RECORD_TOOL["input_schema"]


def write_brief(queue: list[dict], gyms: dict, overrides: dict, out: Path = OUT_DIR) -> None:
    out.mkdir(exist_ok=True)
    fields = []
    for name in SCHEMA["required"]:
        spec = SCHEMA["properties"][name]
        kind = " | ".join(f'"{v}"' for v in spec["enum"]) if "enum" in spec else spec["type"]
        fields.append(f"- `{name}` ({kind}){': ' + spec['description'] if spec.get('description') else ''}")
    example = {"fighter_id": "jane-doe", **{k: ([] if SCHEMA["properties"][k]["type"] == "array" else 0
                                               if SCHEMA["properties"][k]["type"] == "number" else "")
                                            for k in SCHEMA["required"]}}
    parts = [
        "# Gym research brief", "",
        "## Rules", "", SYSTEM_RULES, "",
        "## Answer format", "",
        "Write `research/findings.json`: a JSON list with one object per fighter below. Each object has "
        "`fighter_id` (as given below) and these fields:", "", *fields, "",
        "Shape of one entry:", "", "```json", json.dumps(example, indent=2), "```", "",
        f"## Fighters ({len(queue)})", "",
    ]
    for f in queue:
        parts += [f"### `{f['id']}`", "", "```", fighter_prompt(f), "```", ""]
    parts += ["## Known gyms", "", "```", known_gyms_block(gyms, overrides), "```", ""]
    (out / "brief.md").write_text("\n".join(parts), encoding="utf-8")
    write_json(out / "queue.json", queue)


def check(d: dict) -> list[str]:
    """What is wrong with one finding (empty if nothing)."""
    problems = [f"missing {k}" for k in SCHEMA["required"] if k not in d]
    for k, spec in SCHEMA["properties"].items():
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
        apply_finding(finding, fighters, gyms, geocoder, log=log, model=MODEL_LABEL)
    return rejected


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("queue", help="write the research brief for the fighters due for research")
    q.add_argument("--limit", type=int, default=15, help="most fighters this run (keeps within plan limits)")
    q.add_argument("--only", nargs="*", default=[], help="research these fighters (names) instead")
    a = sub.add_parser("apply", help="check and store the session's findings")
    a.add_argument("findings", type=Path)
    args = ap.parse_args(argv)

    fighters, gyms = read_json(FIGHTERS_PATH, {}), read_json(GYMS_PATH, {})
    if args.cmd == "queue":
        overrides = read_json(OVERRIDES_PATH, {})
        queue = research_queue(read_json(RANKINGS_PATH, None), fighters, gyms, overrides, args.only)
        write_brief(queue[: args.limit], gyms, overrides)
        print(f"[session] {min(len(queue), args.limit)} fighter(s) to research ({len(queue)} due); see research/brief.md")
        return 0

    queue = read_json(OUT_DIR / "queue.json", [])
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
