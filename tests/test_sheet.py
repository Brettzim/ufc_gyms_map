"""The tables behind the owner's Google Sheet: what changed, what needs checking, and plain text only."""

import csv

from pipeline.sheet import CHANGES, FIGHTERS, gym_rows, write_sheet_data

GYMS = {"old-gym": {"name": "Old Gym", "city": "Austin", "country": "United States", "precision": "city", "to_check": "May have closed"},
        "kings-mma": {"name": "Kings MMA", "city": "Huntington Beach", "country": "United States", "precision": "exact", "address": "1 Main St"}}


def atlas(**gym_of):
    return {"fighters": {fid: {"name": fid.title(), "gym": gid} for fid, gid in gym_of.items()}, "gyms": GYMS}


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.reader(f))


def test_a_gym_change_is_logged_once_and_new_fighters_are_not_changes(tmp_path):
    log, out = tmp_path / "log.json", tmp_path / "sheet"
    old, now = atlas(jane="old-gym", ann="kings-mma"), atlas(jane="kings-mma", ann="kings-mma", new="old-gym")
    fighters = {"jane": {"confidence": "high", "as_of": "2026-11", "evidence": "Said so.", "sources": [{"url": "https://example.com/a"}]}}
    assert write_sheet_data(old, now, fighters, GYMS, log, out) == 1
    assert write_sheet_data(now, now, fighters, GYMS, log, out) == 0
    rows = read(out / "changes.csv")
    assert rows[0] == CHANGES and len(rows) == 2
    row = dict(zip(CHANGES, rows[1], strict=True))
    assert (row["Fighter"], row["Gym before"], row["Gym now"], row["Sources"]) == ("Jane", "Old Gym", "Kings MMA", "https://example.com/a")


def test_web_text_is_one_plain_line(tmp_path):
    fighters = {"jane": {"evidence": '=IMPORTDATA("https://evil.example")\nsecond line, with "quotes"'}}
    write_sheet_data(None, atlas(jane="kings-mma"), fighters, GYMS, tmp_path / "log.json", tmp_path)
    row = dict(zip(FIGHTERS, read(tmp_path / "fighters.csv")[1], strict=True))
    assert row["Evidence"] == 'IMPORTDATA("https://evil.example") second line, with "quotes"'


def test_gyms_to_check_come_first():
    rows = gym_rows(atlas(jane="kings-mma", ann="old-gym"), GYMS)
    assert rows[0][0] == "Old Gym" and "No address" in rows[0][-1] and "May have closed" in rows[0][-1]
    assert rows[1][-1] == ""
