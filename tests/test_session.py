"""The monthly research CSV is checked before it is stored, stored once, and can be reviewed."""

import csv

from pipeline.gym_csv import COLUMNS, apply_file, latest_file, month_path, read_file, to_row, write_file
from pipeline.session import write_review


class StubGeocoder:
    def city(self, *a):
        return (33.66, -118.0)


def finding(**over):
    d = {"fighter_id": "jane-doe", "status": "found", "gym_name": "Kings MMA", "known_gym_id": "",
         "address": "17642 Beach Blvd, Huntington Beach, CA", "city": "Huntington Beach", "region": "California",
         "country": "USA", "latitude": 33.70, "longitude": -117.99, "coordinate_precision": "exact",
         "also_trains_at": [], "confidence": "high", "as_of": "2026-11", "evidence": "Fight-week interview.",
         "sources": [{"url": "https://example.com/a", "title": "A"}], "previous_gym_status": "no_previous",
         "tapology_url": ""}
    d.update(over)
    return d


def test_rows_are_checked_stored_once_and_bad_ones_rejected(tmp_path):
    path = month_path("202612", tmp_path)
    write_file(path, [to_row(finding(), "Jane Doe"), to_row(finding(fighter_id="someone-else"), "Someone Else"),
                      to_row(finding(fighter_id="ann-roe", confidence="sure"), "Ann Roe")])
    names = {"jane-doe": "Jane Doe", "ann-roe": "Ann Roe"}
    fighters, gyms = {}, {}
    stored, same, rejected = apply_file(path, names, fighters, gyms, StubGeocoder(), log=lambda *a: None)
    rec = fighters["jane-doe"]
    assert (stored, same) == (1, 0)
    assert gyms[rec["gym"]]["name"] == "Kings MMA" and rec["model"] == "claude-code-session"
    assert gyms[rec["gym"]]["address"].startswith("17642 Beach Blvd")
    assert rec["sources"] == [{"url": "https://example.com/a", "title": "A"}]
    assert len(rejected) == 2 and "someone-else" in rejected[0] and "confidence" in rejected[1]
    # Running again stores nothing new; editing a row stores it again.
    assert apply_file(path, names, fighters, gyms, StubGeocoder(), log=lambda *a: None)[:2] == (0, 1)
    write_file(path, [to_row(finding(confidence="medium"), "Jane Doe")])
    assert apply_file(path, names, fighters, gyms, StubGeocoder(), log=lambda *a: None)[:2] == (1, 0)
    assert fighters["jane-doe"]["confidence"] == "medium"


def test_plain_text_lists_and_name_only_rows_are_read(tmp_path):
    path = month_path("202701", tmp_path)
    row = {k: "" for k in COLUMNS} | {
        "fighter_name": "Jane Doe", "status": "found", "also_trains_at": "Gym B; Gym C",
        "sources": "https://example.com/a | https://example.com/b", "latitude": "", "longitude": "1.5"}
    write_file(path, [row])
    d = read_file(path)[0]
    assert d["fighter_id"] == "jane-doe" and d["also_trains_at"] == ["Gym B", "Gym C"]
    assert [s["url"] for s in d["sources"]] == ["https://example.com/a", "https://example.com/b"]
    assert (d["latitude"], d["longitude"]) == (0.0, 1.5)
    write_file(month_path("202612", tmp_path), [row])
    assert latest_file(tmp_path).name == "fighter_gyms_202701.csv"


def test_review_lists_movers_first(tmp_path):
    queue = [{"id": "jane-doe", "name": "Jane Doe", "ranked_as": ["Flyweight #3"]},
             {"id": "ann-roe", "name": "Ann Roe", "ranked_as": ["Flyweight #4"]}]
    gyms = {"a": {"name": "Gym A", "city": "X", "country": "USA"}, "b": {"name": "Gym B", "city": "Y", "country": "USA"}}
    before = {"fighters": {"jane-doe": {"gym": "a"}, "ann-roe": {"gym": "a"}}, "gyms": gyms}
    fighters = {"jane-doe": {"gym": "a", "confidence": "high"}, "ann-roe": {"gym": "b", "confidence": "low"}}
    assert write_review(queue, before, fighters, gyms, {}, out=tmp_path) == (2, 1)
    rows = list(csv.DictReader(open(tmp_path / "review.csv")))
    assert [r["Fighter"] for r in rows] == ["Ann Roe", "Jane Doe"]
    assert rows[0]["Moved"] == "YES" and rows[0]["Gym before"] == "Gym A (X, USA)" and rows[0]["Gym now"] == "Gym B (Y, USA)"
