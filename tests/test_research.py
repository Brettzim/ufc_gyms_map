"""Checking and storing a research finding."""

from pipeline.research import Finding, apply_finding, known_gyms_block


def answer(**overrides):
    data = {
        "status": "found", "gym_name": "Kings MMA", "known_gym_id": "", "city": "Huntington Beach",
        "region": "California", "country": "USA", "latitude": 33.70, "longitude": -117.99,
        "coordinate_precision": "exact", "also_trains_at": [], "confidence": "high", "as_of": "2026-10",
        "evidence": "Trains at Kings.", "sources": [{"url": "https://example.com/news/jane", "title": "News"}],
        "previous_gym_status": "no_previous", "tapology_url": "",
    }
    data.update(overrides)
    return data


class StubGeocoder:
    def __init__(self, point):
        self.point = point

    def city(self, *a):
        return self.point


def test_apply_finding_drops_invented_sources_and_keeps_good_coords():
    fighters, gyms = {}, {}
    f = Finding("jane-doe", "Jane Doe", answer(sources=[
        {"url": "https://example.com/news/jane", "title": "real"},
        {"url": "https://made-up.example/page", "title": "invented"},
    ]), seen_urls={"example.com/news/jane"})
    apply_finding(f, fighters, gyms, StubGeocoder((33.66, -118.0)), log=lambda *_: None)
    rec = fighters["jane-doe"]
    assert [s["title"] for s in rec["sources"]] == ["real"]
    assert "unverified" in rec["notes"]
    gym = gyms[rec["gym"]]
    assert gym["precision"] == "exact" and gym["lat"] == 33.7 and gym["cc"] == "US"


def test_apply_finding_replaces_far_away_coords_with_city_centre():
    fighters, gyms = {}, {}
    f = Finding("jane-doe", "Jane Doe", answer(latitude=40.0, longitude=-74.0),
                seen_urls={"example.com/news/jane"})
    apply_finding(f, fighters, gyms, StubGeocoder((33.66, -118.0)), log=lambda *_: None)
    gym = gyms[fighters["jane-doe"]["gym"]]
    assert (gym["lat"], gym["lon"], gym["precision"]) == (33.66, -118.0, "city")


def test_apply_finding_reuses_known_gym_and_downgrades_unsourced():
    gyms = {"kings-mma-huntington-beach": {"name": "Kings MMA", "city": "Huntington Beach", "cc": "US",
                                           "lat": 33.7, "lon": -118.0, "precision": "exact", "aliases": []}}
    fighters = {}
    f = Finding("jane-doe", "Jane Doe", answer(gym_name="Kings MMA Academy", sources=[]), seen_urls=set())
    apply_finding(f, fighters, gyms, StubGeocoder(None), log=lambda *_: None)
    assert fighters["jane-doe"]["gym"] == "kings-mma-huntington-beach"
    assert fighters["jane-doe"]["confidence"] == "low"
    assert "Kings MMA Academy" in gyms["kings-mma-huntington-beach"]["aliases"]
    assert len(gyms) == 1


KINGS = {"kings-mma-huntington-beach": {"name": "Kings MMA", "city": "Huntington Beach", "cc": "US",
                                        "lat": 33.7, "lon": -118.0, "precision": "legacy", "aliases": []}}
OLD = {"jane-doe": {"name": "Jane Doe", "status": "found", "gym": "kings-mma-huntington-beach",
                    "method": "legacy", "confidence": "low", "sources": []}}


def test_inconclusive_answer_keeps_previous_pin():
    fighters, gyms = {k: dict(v) for k, v in OLD.items()}, dict(KINGS)
    f = Finding("jane-doe", "Jane Doe", answer(status="not_found", gym_name="", sources=[],
                                                    previous_gym_status="unclear", evidence="Nothing recent."))
    apply_finding(f, fighters, gyms, StubGeocoder(None), log=lambda *_: None)
    rec = fighters["jane-doe"]
    assert rec["gym"] == "kings-mma-huntington-beach" and rec["method"] == "legacy"
    assert rec["last_attempt"] and rec["last_attempt_note"] == "Nothing recent."


def test_left_previous_gym_removes_pin():
    fighters, gyms = {k: dict(v) for k, v in OLD.items()}, dict(KINGS)
    f = Finding("jane-doe", "Jane Doe", answer(status="not_found", gym_name="", sources=[],
                                                    previous_gym_status="left"))
    apply_finding(f, fighters, gyms, StubGeocoder(None), log=lambda *_: None)
    assert fighters["jane-doe"]["gym"] is None and fighters["jane-doe"]["status"] == "not_found"


def test_tapology_link_kept_only_if_seen_and_matching():
    tap = "https://www.tapology.com/fightcenter/fighters/42-jane-doe"
    for seen, expected in (({"example.com/news/jane", "tapology.com/fightcenter/fighters/42-jane-doe"}, tap),
                           ({"example.com/news/jane"}, None)):
        fighters, gyms = {}, {}
        f = Finding("jane-doe", "Jane Doe", answer(tapology_url=tap), seen_urls=seen)
        apply_finding(f, fighters, gyms, StubGeocoder((33.66, -118.0)), log=lambda *_: None)
        assert fighters["jane-doe"].get("tapology") == expected



def test_known_gyms_include_the_owners_manual_fixes():
    gyms = {"old-name": {"name": "Old Name", "city": "Port Kembla", "country": "Australia"}}
    overrides = {"gyms": {"_example": {}, "old-name": {"name": "Freestyle MMA"},
                          "new-gym": {"name": "GAEA Project", "city": "São Caetano do Sul", "country": "Brazil"}}}
    block = known_gyms_block(gyms, overrides)
    assert "old-name | Freestyle MMA | Port Kembla, Australia" in block
    assert "new-gym | GAEA Project | São Caetano do Sul, Brazil" in block
    assert "Old Name" not in block and "_example" not in block


def test_listing_only_sources_lower_confidence():
    listing = [{"url": "https://www.ufc.com/athlete/jane-doe", "title": "UFC.com"},
               {"url": "https://www.sherdog.com/fighter/Jane-Doe-1", "title": "Sherdog"}]
    interview = listing + [{"url": "https://example.com/news/jane", "title": "Fight-week interview"}]
    for sources, expected in ((listing, "low"), (interview, "high")):
        fighters, gyms = {}, {}
        seen = {"ufc.com/athlete/jane-doe", "sherdog.com/fighter/jane-doe-1", "example.com/news/jane"}
        f = Finding("jane-doe", "Jane Doe", answer(sources=sources), seen_urls=seen)
        apply_finding(f, fighters, gyms, StubGeocoder((33.66, -118.0)), log=lambda *_: None)
        assert fighters["jane-doe"]["confidence"] == expected
