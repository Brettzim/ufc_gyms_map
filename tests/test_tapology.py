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
