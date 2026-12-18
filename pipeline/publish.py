"""Publish the monthly gym research from the research session's branch (GitHub Actions only).

The research session (gym-research.md) commits research/fighter_gyms_YYYYMM.csv to its own branch
and never pushes to main. This step, run by .github/workflows/research.yml with the code on main,
looks at those branches and copies ONE file into main: the newest monthly research file, once it
has a row for every ranked fighter. Nothing else from the branch is used: no code, no data files,
no workflow. The site's own update then stores the rows with the usual checks.

    python -m pipeline.publish            prints what it found; writes the file only with --write

A file is taken when:
* it is research/fighter_gyms_YYYYMM.csv for this month or last month,
* the last commit that changed it on the branch says "Monthly gym research" (runs the owner wants
  to review first use other messages and are published by hand),
* that commit is newer than main's version of the file, and the contents differ,
* it is under 1 MB and 600 rows, has the expected header, and covers every ranked fighter.
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import subprocess
import sys
from datetime import date

from .common import RANKINGS_PATH, read_json
from .gym_csv import COLUMNS, RESEARCH_DIR, parse_row

BRANCH_PREFIXES = ("origin/claude/", "origin/gym-research-")
MESSAGE = "Monthly gym research"
MAX_BYTES = 1_000_000
MAX_ROWS = 600


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def _git_ok(*args: str) -> bool:
    return subprocess.run(["git", *args], capture_output=True).returncode == 0


def months(today: date | None = None) -> list[str]:
    """This month and last month, newest first, as YYYYMM."""
    t = today or date.today()
    prev = date(t.year - 1, 12, 1) if t.month == 1 else date(t.year, t.month - 1, 1)
    return [t.strftime("%Y%m"), prev.strftime("%Y%m")]


def check_csv(text: str, ranked_ids: set[str]) -> str | None:
    """Return why the file can't be published, or None if it can."""
    if len(text.encode("utf-8")) > MAX_BYTES:
        return "file is over 1 MB"
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames != COLUMNS:
        return "header doesn't match the answer format"
    rows = [r for r in reader if any((v or "").strip() for v in r.values())]
    if len(rows) > MAX_ROWS:
        return f"{len(rows)} rows (more than {MAX_ROWS})"
    try:
        ids = {parse_row(r)["fighter_id"] for r in rows}
    except Exception as exc:  # noqa: BLE001 - any unreadable row blocks the file
        return f"a row can't be read ({exc})"
    missing = ranked_ids - ids
    if missing:
        return f"{len(missing)} ranked fighter(s) have no row yet"
    return None


def find(today: date | None = None, log=print) -> tuple[str, str, str] | None:
    """(branch, path, text) of the file to publish, or None."""
    ranked = read_json(RANKINGS_PATH, {}) or {}
    ranked_ids = {e["id"] for es in (ranked.get("divisions") or {}).values() for e in es}
    if not ranked_ids:
        log("no stored rankings; nothing to check against")
        return None
    branches = [b for b in _git("for-each-ref", "--format=%(refname:short)", "refs/remotes/origin").split()
                if b.startswith(BRANCH_PREFIXES)]
    for month in months(today):
        path = f"research/fighter_gyms_{month}.csv"
        main_text = _git("show", f"origin/main:{path}") if _git_ok("cat-file", "-e", f"origin/main:{path}") else None
        main_time = int(_git("log", "-1", "--format=%ct", "origin/main", "--", path).strip() or 0)
        best = None
        for b in branches:
            if not _git_ok("cat-file", "-e", f"{b}:{path}"):
                continue
            last = _git("log", "-1", "--format=%ct%x09%s", b, "--", path).strip()
            if not last:
                continue
            when, subject = last.split("\t", 1)
            if int(when) <= main_time or not subject.startswith(MESSAGE):
                continue
            text = _git("show", f"{b}:{path}")
            if text == main_text:
                continue
            problem = check_csv(text, ranked_ids)
            if problem:
                log(f"{b}: {path} not ready: {problem}")
                continue
            if best is None or int(when) > best[0]:
                best = (int(when), b, text)
        if best:
            return best[1], path, best[2]
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true", help="copy the file into research/ on this checkout")
    args = ap.parse_args(argv)
    found = find()
    if not found:
        print("[publish] no finished monthly research to publish")
        return 0
    branch, path, text = found
    print(f"[publish] {path} from {branch}: ready")
    if args.write:
        RESEARCH_DIR.mkdir(exist_ok=True)
        (RESEARCH_DIR / os.path.basename(path)).write_text(text, encoding="utf-8")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
                fh.write(f"path={path}\nbranch={branch}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
