"""Tapology profile links: picked from Wikipedia pages and from AI research."""

from pipeline.tapology import profile_for, update_links

PAGE = """
<a href="https://www.tapology.com/fightcenter/bouts/74976-ommac-15-paddy-the-baddie-pimblett-vs-x">bout</a>
<a href="https://www.tapology.com/fightcenter/fighters/11111-tony-ferguson">opponent</a>
<a href="https://www.tapology.com/fightcenter/fighters/36807-paddy-pimblett">profile</a>
"""


def test_picks_the_fighters_own_profile_not_an_opponents():
    assert profile_for("Paddy Pimblett", PAGE) == "https://www.tapology.com/fightcenter/fighters/36807-paddy-pimblett"
    assert profile_for("Islam Makhachev", PAGE) is None


def test_matches_accents_nicknames_and_suffixes():
    assert profile_for("Valter Walker", "tapology.com/fightcenter/fighters/267496-valter-walker-the-clean-monster")
    assert profile_for("Patrício Pitbull", "https://www.tapology.com/fightcenter/fighters/5-patricio-pitbull-freire")
    assert profile_for("Raul Rosas Jr.", "https://www.tapology.com/fightcenter/fighters/9-raul-rosas")


def test_update_links_skips_known_and_recent_misses():
    cache = {"a": {"url": "https://www.tapology.com/fightcenter/fighters/1-a", "checked": "2026-01-01"},
             "b": {"url": None, "checked": "2099-01-01"}}
    fetched = []

    def fetch(url):
        fetched.append(url)
        return PAGE

    fighters = [{"id": "a", "name": "A", "wiki": "w/a"}, {"id": "b", "name": "B", "wiki": "w/b"},
                {"id": "paddy-pimblett", "name": "Paddy Pimblett", "wiki": "w/paddy"},
                {"id": "c", "name": "C"}]
    assert update_links(fighters, cache, fetch, pause=0) == 1
    assert fetched == ["w/paddy"]
    assert cache["paddy-pimblett"]["url"].endswith("36807-paddy-pimblett")


def _fake_api(responses):
    """fetch() stand-in: picks a canned JSON reply by a substring of the request URL."""
    import json
    calls = []

    def fetch(url):
        calls.append(url)
        for key, reply in responses.items():
            if key in url:
                return json.dumps(reply(url) if callable(reply) else reply)
        raise RuntimeError(f"unexpected {url}")
    return fetch, calls


def test_wikidata_ids_become_profile_links_and_win_over_page_links():
    from urllib.parse import parse_qs, urlparse
    from pipeline.tapology import wikidata_links

    def expand(url):
        text = parse_qs(urlparse(url).query)["text"][0]
        vals = {"Q1": "90075-petr-yan", "Q2": "amanda-nunes-lioness-of-the-ring", "Q3": ""}
        parts = [vals[p.split("from=")[1].rstrip("}")] for p in text.split("\n@@\n")]
        return {"expandtemplates": {"wikitext": "\n@@\n".join(parts)}}

    fetch, _ = _fake_api({
        "prop=pageprops": {"query": {
            "normalized": [{"from": "Petr_Yan", "to": "Petr Yan"}],
            "redirects": [{"from": "Amanda Nunes", "to": "Amanda Nunes (fighter)"}],
            "pages": {"1": {"title": "Petr Yan", "pageprops": {"wikibase_item": "Q1"}},
                      "2": {"title": "Amanda Nunes (fighter)", "pageprops": {"wikibase_item": "Q2"}},
                      "3": {"title": "Charles Oliveira", "pageprops": {"wikibase_item": "Q3"}}}}},
        "expandtemplates": expand,
    })
    cache = {"petr-yan": {"url": "https://www.tapology.com/fightcenter/fighters/1-wrong-petr-yan", "checked": "2026-01-01"}}
    fighters = [{"id": "petr-yan", "name": "Petr Yan", "wiki": "https://en.wikipedia.org/wiki/Petr_Yan"},
                {"id": "amanda-nunes", "name": "Amanda Nunes", "wiki": "https://en.wikipedia.org/wiki/Amanda_Nunes"},
                {"id": "charles-oliveira", "name": "Charles Oliveira", "wiki": "https://en.wikipedia.org/wiki/Charles_Oliveira"}]
    assert wikidata_links(fighters, cache, fetch, log=lambda *a: None) == 2
    assert cache["petr-yan"]["url"] == "https://www.tapology.com/fightcenter/fighters/90075-petr-yan"
    assert cache["amanda-nunes"]["url"].endswith("/amanda-nunes-lioness-of-the-ring")
    assert "charles-oliveira" not in cache


def test_other_language_pages_fill_the_gaps():
    from pipeline.tapology import other_language_links
    fetch, calls = _fake_api({
        "en.wikipedia.org": {"query": {"pages": {"1": {"langlinks": [{"lang": "de", "*": "Charles Oliveira"}, {"lang": "pt", "*": "Charles Oliveira"}]}}}},
        "pt.wikipedia.org": {"query": {"pages": {"1": {"extlinks": [
            {"*": "https://www.tapology.com/fightcenter/fighters/9999-dustin-poirier"},
            {"*": "https://www.tapology.com/fightcenter/fighters/12345-charles-oliveira-do-bronx"}]}}}},
    })
    cache = {}
    fighters = [{"id": "charles-oliveira", "name": "Charles Oliveira", "wiki": "https://en.wikipedia.org/wiki/Charles_Oliveira"}]
    assert other_language_links(fighters, cache, fetch, pause=0) == 1
    assert cache["charles-oliveira"]["url"].endswith("12345-charles-oliveira-do-bronx")
    assert not any("de.wikipedia" in c for c in calls)  # Portuguese is tried first and has it
    assert other_language_links(fighters, cache, fetch, pause=0) == 0  # known now: no more calls


def test_name_check_allows_spelling_variants_but_not_another_fighter():
    from pipeline.tapology import name_matches
    assert name_matches("Serghei Spivac", "90068-sergey-spivak")
    assert name_matches("Alexander Volkanovski", "41705-alex-volkanski")
    assert name_matches("Su Mudaerji", "130802-sumidaerji")
    assert name_matches("Yan Xiaonan", "12602-xiao-nan-yang-fury")
    assert name_matches("Amanda Nunes", "amanda-nunes-lioness-of-the-ring")
    assert not name_matches("Asu Almabayev", "127726-khamzat-sakalov")
