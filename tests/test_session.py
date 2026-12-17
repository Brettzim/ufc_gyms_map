"""Findings written by the research session are checked before they are stored, and can be reviewed."""

import csv

from pipeline.session import apply_findings, write_review


class StubGeocoder:
    def city(self, *a):
        return (33.66, -118.0)


def finding(**over):
    d = {"fighter_id": "jane-doe", "status": "found", "gym_name": "Kings MMA", "known_gym_id": "",
         "city": "Huntington Beach", "region": "California", "country": "USA", "latitude": 33.70,
         "longitude": -117.99, "coordinate_precision": "exact", "also_trains_at": [], "confidence": "high",
         "as_of": "2026-11", "evidence": "Fight-week interview.", "sources": [{"url": "https://example.com/a", "title": "A"}],
         "previous_gym_status": "no_previous", "tapology_url": ""}
    d.update(over)
    return d


def test_valid_findings_are_stored_and_bad_ones_rejected():
    queue = [{"id": "jane-doe", "name": "Jane Doe"}]
    fighters, gyms = {}, {}
    rejected = apply_findings([finding(), finding(fighter_id="someone-else"), finding(confidence="sure")],
                              queue, fighters, gyms, StubGeocoder(), log=lambda *a: None)
    rec = fighters["jane-doe"]
    assert gyms[rec["gym"]]["name"] == "Kings MMA" and rec["model"] == "claude-code-session"
    assert rec["sources"] == [{"url": "https://example.com/a", "title": "A"}]
    assert len(rejected) == 2 and "not in research/queue.json" in rejected[0] and "confidence" in rejected[1]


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
