"""The monthly gym research files: research/fighter_gyms_YYYYMM.csv.

A research session (gym-research.md) writes one row per ranked fighter to the month's file. Each
pipeline.update run stores the rows of the newest file, checking each one first (pipeline/research.py).
A row is stored once: a row already stored from that file is skipped until it is edited.

The columns are the Answer format in gym-research.md. `also_trains_at` and `sources` hold JSON
lists; plain text is accepted too (names separated by ";", URLs separated by "|" or spaces).
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import date
from pathlib import Path

from .common import slugify
from .research import Finding, _norm_url, apply_finding, check

RESEARCH_DIR = Path(__file__).resolve().parent.parent / "research"
FILE_RE = re.compile(r"^fighter_gyms_(\d{6})\.csv$")

COLUMNS = [
    "fighter_name", "fighter_id", "status", "gym_name", "known_gym_id", "address", "city", "region",
    "country", "latitude", "longitude", "coordinate_precision", "also_trains_at", "confidence", "as_of",
    "evidence", "sources", "previous_gym_status", "tapology_url",
]


def month_path(month: str | None = None, folder: Path = RESEARCH_DIR) -> Path:
    """The file for a month (YYYYMM), this month by default."""
    return folder / f"fighter_gyms_{month or date.today().strftime('%Y%m')}.csv"


def monthly_files(folder: Path = RESEARCH_DIR) -> list[Path]:
    """Every monthly file, oldest first."""
    return sorted(p for p in folder.glob("fighter_gyms_*.csv") if FILE_RE.match(p.name))


def latest_file(folder: Path = RESEARCH_DIR) -> Path | None:
    files = monthly_files(folder)
    return files[-1] if files else None


def _json_or_none(cell: str):
    try:
        return json.loads(cell)
    except ValueError:
        return None


def _list(cell: str) -> list[str]:
    cell = (cell or "").strip()
    value = _json_or_none(cell) if cell.startswith("[") else None
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [part.strip() for part in cell.split(";") if part.strip()]


def _sources(cell: str) -> list[dict]:
    cell = (cell or "").strip()
    value = _json_or_none(cell) if cell.startswith("[") else None
    if isinstance(value, list):
        out = []
        for s in value:
            if isinstance(s, dict) and s.get("url"):
                out.append({"url": str(s["url"]).strip(), "title": str(s.get("title") or "").strip()})
            elif isinstance(s, str) and s.strip():
                out.append({"url": s.strip(), "title": ""})
        return out
    return [{"url": u, "title": ""} for u in re.split(r"[\s|]+", cell) if u.startswith("http")]


def _number(cell: str) -> float | str:
    try:
        return float(cell) if (cell or "").strip() else 0.0
    except ValueError:
        return cell   # check() doesn't type-check numbers; apply_finding would fail, so reject below


def parse_row(row: dict) -> dict:
    """One CSV row as a finding (the dict apply_finding takes), with its fighter_id resolved."""
    d = {k: (row.get(k) or "").strip() for k in COLUMNS if k in row}
    d["fighter_id"] = d.get("fighter_id") or slugify(d.get("fighter_name", ""))
    for k in ("latitude", "longitude"):
        if k in d:
            d[k] = _number(d[k])
    if "also_trains_at" in d:
        d["also_trains_at"] = _list(d["also_trains_at"])
    if "sources" in d:
        d["sources"] = _sources(d["sources"])
    return d


def read_file(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [parse_row(r) for r in csv.DictReader(fh) if any((v or "").strip() for v in r.values())]


def to_row(d: dict, name: str) -> dict:
    """A finding as a CSV row (the inverse of parse_row)."""
    row = {k: d.get(k, "") for k in COLUMNS}
    row["fighter_name"], row["fighter_id"] = name, d["fighter_id"]
    row["also_trains_at"] = json.dumps(d.get("also_trains_at") or [], ensure_ascii=False)
    row["sources"] = json.dumps(d.get("sources") or [], ensure_ascii=False)
    for k in ("latitude", "longitude"):
        row[k] = d.get(k) or 0
    return row


def write_file(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)


def _row_key(path: Path, d: dict) -> str:
    digest = hashlib.sha1(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    return f"{path.name}:{digest}"


def apply_file(path: Path, names: dict[str, str], fighters: dict, gyms: dict, geocoder,
               log=print) -> tuple[int, int, list[str]]:
    """Store the file's rows. `names` maps each ranked fighter's id to their name.

    Returns (stored, already stored, rejected lines)."""
    stored, unchanged, rejected = 0, 0, []
    for n, d in enumerate(read_file(path), start=2):
        fid = d["fighter_id"]
        problems = check(d)
        if fid not in names:
            problems.insert(0, f"'{fid}' is not a ranked fighter's id")
        if any(isinstance(d.get(k), str) for k in ("latitude", "longitude")):
            problems.append("latitude and longitude must be numbers")
        if problems:
            rejected.append(f"row {n} ({d.get('fighter_name') or fid}): {'; '.join(problems)}")
            continue
        key = _row_key(path, d)
        if (fighters.get(fid) or {}).get("research_row") == key:
            unchanged += 1
            continue
        urls = [s["url"] for s in d["sources"]] + [d.get("tapology_url") or ""]
        finding = Finding(fid, names[fid], {k: v for k, v in d.items() if k not in ("fighter_id", "fighter_name")},
                          seen_urls={_norm_url(u) for u in urls if u})
        apply_finding(finding, fighters, gyms, geocoder, log=log)
        fighters[fid]["research_row"] = key
        stored += 1
    return stored, unchanged, rejected
