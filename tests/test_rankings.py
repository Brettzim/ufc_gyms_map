import gzip
from pathlib import Path

from pipeline.rankings import fingerprint, merge, parse_ufc, parse_wikipedia, validate

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return gzip.decompress((FIX / name).read_bytes()).decode("utf-8")


WIKI = parse_wikipedia(load("wikipedia_ufc_rankings.html.gz"))
UFC = parse_ufc(load("ufc_rankings.html.gz"))


def test_wikipedia_has_all_divisions_with_champion_plus_15():
    assert validate(WIKI) == []
    assert WIKI["released"] == "2026-11-24"
    assert WIKI["released_note"] == "after UFC Fight Night: Procházka vs. Stirling"
    for div in ("heavyweight", "flyweight", "womens-strawweight"):
        fighters = WIKI["divisions"][div]
        assert len(fighters) == 16
        assert fighters[0]["rank"] == "C"


def test_wikipedia_skips_meta_rankings_and_reads_media_rankings():
    # The "meta" table ranks Alex Pereira #1 at LHW; the official (media) list does not.
    lhw = WIKI["divisions"]["light-heavyweight"]
    assert lhw[1]["name"] == "Magomed Ankalaev"


def test_wikipedia_enrichment_fields():
    lopes = next(f for f in WIKI["divisions"]["featherweight"] if f["id"] == "diego-lopes")
    assert lopes["tied"] and lopes["rank"] == "1"
    assert lopes["cc"] == "BR" and lopes["movement"] == 1
    assert lopes["next_fight"] == {"event": "UFC 335", "opponent": "Charles Oliveira"}
    assert all(f["cc"] for fs in WIKI["divisions"].values() for f in fs)


def test_ufc_parser_uses_official_block_only():
    assert validate(UFC) == []
    assert len(UFC["divisions"]["mens-p4p"]) == 15
    assert UFC["divisions"]["mens-p4p"][0]["name"] == "Islam Makhachev"
    kape = next(f for f in UFC["divisions"]["flyweight"] if f["id"] == "manel-kape")
    assert kape["movement"] == 1 and kape["tied"]


def test_merge_matches_differently_spelled_names_and_agrees_with_wikipedia():
    merged = merge(UFC, WIKI)
    ids = {f["id"] for f in merged["divisions"]["womens-strawweight"]}
    assert "mizuki-inoue" in ids  # ufc.com says just "Mizuki"
    assert all(f.get("cc") for fs in merged["divisions"].values() for f in fs)
    assert fingerprint(merged) == fingerprint(WIKI)


def test_validate_flags_broken_snapshot():
    broken = {"divisions": {"heavyweight": [{"rank": "1", "id": "x", "name": "X"}]}}
    problems = validate(broken)
    assert any("Heavyweight" in p for p in problems)
