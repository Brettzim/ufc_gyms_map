"""The research loop and verification, exercised with a fake Anthropic client."""

from types import SimpleNamespace as NS

import pytest

from pipeline.research import Finding, ResearchError, apply_finding, known_gyms_block, research_fighter

FIGHTER = {"id": "jane-doe", "name": "Jane Doe", "ranked_as": ["Flyweight #3"], "nationality": "USA"}


def usage(searches=0):
    return NS(input_tokens=1000, output_tokens=200, cache_read_input_tokens=0,
              cache_creation_input_tokens=0, server_tool_use=NS(web_search_requests=searches))


def search_block(*urls):
    return NS(type="web_search_tool_result", content=[NS(type="web_search_result", url=u, title="t") for u in urls])


def record_call(**overrides):
    data = {
        "status": "found", "gym_name": "Kings MMA", "known_gym_id": "", "city": "Huntington Beach",
        "region": "California", "country": "USA", "latitude": 33.70, "longitude": -117.99,
        "coordinate_precision": "exact", "also_trains_at": [], "confidence": "high", "as_of": "2026-10",
        "evidence": "Trains at Kings.", "sources": [{"url": "https://example.com/news/jane", "title": "News"}],
        "previous_gym_status": "no_previous", "tapology_url": "",
    }
    data.update(overrides)
    return NS(type="tool_use", name="record_gym", id="tu_1", input=data)


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.responses.pop(0)


def resp(stop, content, searches=0, container=None):
    return NS(stop_reason=stop, content=content, usage=usage(searches),
              container=NS(id=container) if container else None)


def test_resumes_pause_turn_and_returns_tool_input():
    client = FakeClient([
        resp("pause_turn", [search_block("https://example.com/news/jane")], searches=2, container="c1"),
        resp("tool_use", [record_call()], searches=1),
    ])
    f = research_fighter(client, FIGHTER, "Known gyms: (none yet)")
    assert f.data["gym_name"] == "Kings MMA"
    assert f.usage.searches == 3 and f.usage.requests == 2
    assert "example.com/news/jane" in f.seen_urls
    second = client.calls[1]
    assert second["container"] == "c1"                 # container carried across the resume
    assert second["messages"][-1]["role"] == "assistant"  # paused turn echoed back, no extra user msg


def test_nudges_once_when_model_answers_in_prose():
    client = FakeClient([
        resp("end_turn", [NS(type="text", text="She trains at Kings MMA.")]),
        resp("tool_use", [record_call()]),
    ])
    f = research_fighter(client, FIGHTER, "")
    assert f.data["status"] == "found"
    assert client.calls[1]["messages"][-1]["content"].startswith("Please call record_gym")


def test_refusal_and_no_answer_raise():
    with pytest.raises(ResearchError):
        research_fighter(FakeClient([resp("refusal", [])]), FIGHTER, "")
    with pytest.raises(ResearchError):
        research_fighter(FakeClient([resp("end_turn", []), resp("end_turn", [])]), FIGHTER, "")


class StubGeocoder:
    def __init__(self, point):
        self.point = point

    def city(self, *a):
        return self.point


def test_apply_finding_drops_invented_sources_and_keeps_good_coords():
    fighters, gyms = {}, {}
    f = Finding("jane-doe", "Jane Doe", record_call(sources=[
        {"url": "https://example.com/news/jane", "title": "real"},
        {"url": "https://made-up.example/page", "title": "invented"},
    ]).input, seen_urls={"example.com/news/jane"})
    apply_finding(f, fighters, gyms, StubGeocoder((33.66, -118.0)), log=lambda *_: None)
    rec = fighters["jane-doe"]
    assert [s["title"] for s in rec["sources"]] == ["real"]
    assert "unverified" in rec["notes"]
    gym = gyms[rec["gym"]]
    assert gym["precision"] == "exact" and gym["lat"] == 33.7 and gym["cc"] == "US"


def test_apply_finding_replaces_far_away_coords_with_city_centre():
    fighters, gyms = {}, {}
    f = Finding("jane-doe", "Jane Doe", record_call(latitude=40.0, longitude=-74.0).input,
                seen_urls={"example.com/news/jane"})
    apply_finding(f, fighters, gyms, StubGeocoder((33.66, -118.0)), log=lambda *_: None)
    gym = gyms[fighters["jane-doe"]["gym"]]
    assert (gym["lat"], gym["lon"], gym["precision"]) == (33.66, -118.0, "city")


def test_apply_finding_reuses_known_gym_and_downgrades_unsourced():
    gyms = {"kings-mma-huntington-beach": {"name": "Kings MMA", "city": "Huntington Beach", "cc": "US",
                                           "lat": 33.7, "lon": -118.0, "precision": "exact", "aliases": []}}
    fighters = {}
    f = Finding("jane-doe", "Jane Doe", record_call(gym_name="Kings MMA Academy", sources=[]).input, seen_urls=set())
    apply_finding(f, fighters, gyms, StubGeocoder(None), log=lambda *_: None)
    assert fighters["jane-doe"]["gym"] == "kings-mma-huntington-beach"
    assert fighters["jane-doe"]["confidence"] == "low"
    assert "Kings MMA Academy" in gyms["kings-mma-huntington-beach"]["aliases"]
    assert len(gyms) == 1


def search_error(code="too_many_requests"):
    return NS(type="web_search_tool_result", content=NS(type="web_search_tool_result_error", error_code=code))


def test_failed_searches_raise_retryable_instead_of_answering():
    client = FakeClient([resp("tool_use", [search_error(), record_call(
        status="not_found", gym_name="", sources=[], evidence="Search tool was unavailable.")], searches=1)])
    with pytest.raises(ResearchError) as exc:
        research_fighter(client, FIGHTER, "")
    assert exc.value.retryable and "too_many_requests" in str(exc.value)
    assert exc.value.usage.searches == 1


def test_one_failed_search_is_fine_when_others_found_sources():
    client = FakeClient([resp("tool_use", [search_error(), search_block("https://example.com/news/jane"),
                                           record_call()], searches=2)])
    f = research_fighter(client, FIGHTER, "")
    assert f.data["gym_name"] == "Kings MMA" and f.tool_errors == ["search:too_many_requests"]


def test_failed_page_fetches_alone_are_not_retried():
    fetch_error = NS(type="web_fetch_tool_result", content=NS(type="web_fetch_tool_result_error",
                                                               error_code="url_not_accessible"))
    client = FakeClient([resp("tool_use", [search_block("https://example.com/other"), fetch_error,
                                           record_call(status="not_found", gym_name="", sources=[])], searches=1)])
    f = research_fighter(client, FIGHTER, "")
    assert f.data["status"] == "not_found" and f.tool_errors == ["fetch:url_not_accessible"]


KINGS = {"kings-mma-huntington-beach": {"name": "Kings MMA", "city": "Huntington Beach", "cc": "US",
                                        "lat": 33.7, "lon": -118.0, "precision": "legacy", "aliases": []}}
OLD = {"jane-doe": {"name": "Jane Doe", "status": "found", "gym": "kings-mma-huntington-beach",
                    "method": "legacy", "confidence": "low", "sources": []}}


def test_inconclusive_answer_keeps_previous_pin():
    fighters, gyms = {k: dict(v) for k, v in OLD.items()}, dict(KINGS)
    f = Finding("jane-doe", "Jane Doe", record_call(status="not_found", gym_name="", sources=[],
                                                    previous_gym_status="unclear", evidence="Nothing recent.").input)
    apply_finding(f, fighters, gyms, StubGeocoder(None), log=lambda *_: None)
    rec = fighters["jane-doe"]
    assert rec["gym"] == "kings-mma-huntington-beach" and rec["method"] == "legacy"
    assert rec["last_attempt"] and rec["last_attempt_note"] == "Nothing recent."


def test_left_previous_gym_removes_pin():
    fighters, gyms = {k: dict(v) for k, v in OLD.items()}, dict(KINGS)
    f = Finding("jane-doe", "Jane Doe", record_call(status="not_found", gym_name="", sources=[],
                                                    previous_gym_status="left").input)
    apply_finding(f, fighters, gyms, StubGeocoder(None), log=lambda *_: None)
    assert fighters["jane-doe"]["gym"] is None and fighters["jane-doe"]["status"] == "not_found"


def test_tapology_link_kept_only_if_seen_and_matching():
    tap = "https://www.tapology.com/fightcenter/fighters/42-jane-doe"
    for seen, expected in (({"example.com/news/jane", "tapology.com/fightcenter/fighters/42-jane-doe"}, tap),
                           ({"example.com/news/jane"}, None)):
        fighters, gyms = {}, {}
        f = Finding("jane-doe", "Jane Doe", record_call(tapology_url=tap).input, seen_urls=seen)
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
