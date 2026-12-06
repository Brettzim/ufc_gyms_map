"""Findings written by the weekly Claude Code session go through the same checks as the API ones."""

from pipeline.session import apply_findings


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
