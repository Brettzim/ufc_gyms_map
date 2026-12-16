"""Static pages for search engines: one per gym, one per ranked fighter, two directories and a sitemap.

The map is a JavaScript app, so its gyms and fighters are invisible to a crawler that doesn't run
it, and none of them has its own address to rank for searches like "where does Alexander Volkanovski
train". These pages give each one a plain HTML page built from the same atlas.json the map loads,
each linking back to that gym or fighter on the map.

    python -m pipeline.pages     rebuild them from site/data/atlas.json (pipeline.update also does)

They are generated on every update run and deployed with the site, not committed (see .gitignore).
"""

from __future__ import annotations

import json
import re
import shutil
from html import escape
from pathlib import Path
from urllib.parse import quote

from .common import ATLAS_PATH, FIGHTERS_PATH, OVERRIDES_PATH, SITE_DIR, country_name, read_json

SITE_URL = "https://fightcampfinder.org"
SITE_NAME = "MMA Gym Atlas"
ADSENSE = ('<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?'
           'client=ca-pub-3050085117145274" crossorigin="anonymous"></script>')
# Pages with little text of their own (the directories) carry only this account tag, not the ad
# script: AdSense turns down sites that show ads on screens without content of their own.
ADSENSE_ACCOUNT = '<meta name="google-adsense-account" content="ca-pub-3050085117145274">'
GENERATED = ("gyms", "fighters")  # directories this module owns and rewrites in full
CONFIDENCE = {"high": "High", "medium": "Medium", "low": "Low"}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")


def load_research() -> dict[str, dict]:
    """Each fighter's research record (evidence, sources, date), with the owner's corrections applied."""
    from .build import _apply_overrides
    fighters = read_json(FIGHTERS_PATH, {})
    return _apply_overrides(fighters, {}, read_json(OVERRIDES_PATH, {}))[0]


def _month(day: str | None) -> str:
    """'2026-12-05' or '2026-12' -> 'December 2026'."""
    try:
        y, m = (day or "").split("-")[:2]
        return f"{MONTHS[int(m) - 1]} {y}"
    except (ValueError, IndexError):
        return ""


def _evidence(r: dict | None) -> str:
    """The researched explanation of where a fighter trains, if there is a real one."""
    if not r or r.get("status") != "found" or r.get("method") == "legacy":
        return ""
    text = (r.get("evidence") or "").strip()
    return re.sub(r"^Correction from the site owner:\s*", "", text)


THE = {"United States", "United Kingdom", "Netherlands", "Philippines", "United Arab Emirates", "Czech Republic",
       "Dominican Republic", "Republic of Korea"}


def _country(name: str) -> str:
    """'United States' -> 'the United States', for use in a sentence."""
    return f"the {name}" if name in THE else name


def _first_sentences(text: str, limit: int = 240) -> str:
    out = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if out and len(out) + len(sentence) > limit:
            break
        out = f"{out} {sentence}".strip()
    return out


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _ranks(atlas: dict) -> dict[str, list[tuple[str, str]]]:
    """fighter id -> [(division name, "Champion" | "#3"), ...], weight classes first, then P4P."""
    out: dict[str, list[tuple[str, str]]] = {}
    for d in atlas["divisions"] + atlas.get("p4p", []):
        for r in d["ranks"]:
            out.setdefault(r["f"], []).append((d["name"], "Champion" if r["r"] == "C" else f"#{r['r']}"))
    return out


def _rank_text(ranks: list[tuple[str, str]]) -> str:
    return " · ".join(f"{div} {r}" for div, r in ranks)


def _place(g: dict) -> str:
    return ", ".join(x for x in (g.get("city"), g.get("region"), g.get("country")) if x)


def _maps_url(g: dict) -> str:
    q = f"{g['name']}, {g['address']}" if g.get("address") else f"{g['lat']},{g['lon']}"
    return "https://www.google.com/maps/search/?api=1&query=" + quote(q)


def _jsonld(*items: dict) -> str:
    text = json.dumps(items[0] if len(items) == 1 else list(items), ensure_ascii=False, indent=1)
    return '<script type="application/ld+json">\n' + text.replace("</", "<\\/") + "\n</script>"


def _breadcrumbs(*crumbs: tuple[str, str]) -> dict:
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": name, "item": SITE_URL + path}
        for i, (name, path) in enumerate(crumbs, 1)]}


def _gym_ld(gid: str, g: dict) -> dict:
    address = {"@type": "PostalAddress", "addressLocality": g.get("city"), "addressRegion": g.get("region"),
               "addressCountry": g.get("cc")}
    if g.get("address"):
        address["streetAddress"] = g["address"]
    return {"@type": "ExerciseGym", "name": g["name"], "url": f"{SITE_URL}/gyms/{gid}/",
            "address": {k: v for k, v in address.items() if v},
            "geo": {"@type": "GeoCoordinates", "latitude": g["lat"], "longitude": g["lon"]},
            "hasMap": _maps_url(g)}


def _page(path: str, title: str, description: str, crumbs: str, body: str, ld: list[dict], ads: bool = True) -> str:
    url = SITE_URL + path
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>{escape(title)}</title>
  <meta name="description" content="{escape(description)}">
  <meta name="theme-color" content="#08090b">
  <meta name="color-scheme" content="dark">
  <link rel="canonical" href="{url}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="{SITE_NAME}">
  <meta property="og:title" content="{escape(title)}">
  <meta property="og:description" content="{escape(description)}">
  <meta property="og:url" content="{url}">
  <meta property="og:image" content="{SITE_URL}/og-image.png">
  <meta name="twitter:card" content="summary_large_image">
  <link rel="icon" href="/favicon.svg" type="image/svg+xml">
  <link rel="apple-touch-icon" href="/apple-touch-icon.png">
  <link rel="stylesheet" href="/assets/styles.css">
  <link rel="stylesheet" href="/assets/pages.css">
  {_jsonld(*ld)}
  {ADSENSE if ads else ADSENSE_ACCOUNT}
</head>
<body class="page">
<main>
  <nav class="crumbs" aria-label="Breadcrumb"><a href="/">{SITE_NAME}</a><span aria-hidden="true"> › </span>{crumbs}</nav>
{body}
  <footer><a href="/">Map</a> · <a href="/gyms/">All gyms</a> · <a href="/fighters/">Fighters</a> · <a href="/about.html">About &amp; data</a> · <a href="/privacy.html">Privacy</a></footer>
</main>
</body>
</html>
"""


def _fighter_li(fid: str, f: dict, ranks: list, gym: dict | None) -> str:
    sub = escape(_rank_text(ranks)) + (f" · {escape(gym['name'])}" if gym else "")
    return f'<li><a href="/fighters/{fid}/"><b>{escape(f["name"])}</b></a><span>{sub}</span></li>'


def _rank_phrase(ranks: list[tuple[str, str]]) -> str:
    """[("Lightweight", "Champion"), ("Men's Pound-for-Pound", "#2")] -> 'the UFC Lightweight champion and #2 on the ...'"""
    parts = []
    for div, r in ranks:
        if r == "Champion":
            parts.append(f"the UFC {div} champion")
        elif "Pound" in div:
            parts.append(f"{r} on the {div} list")
        else:
            parts.append(f"ranked {r} at {div}")
    return _join(parts) if parts else "ranked by the UFC"


def _sources(r: dict) -> str:
    items = []
    for src in r.get("sources") or []:
        url = (src.get("url") or "").strip()
        if url.startswith(("https://", "http://")):
            title = (src.get("title") or url).strip()
            items.append(f'<li><a href="{escape(url)}" target="_blank" rel="nofollow noopener">{escape(title)}</a></li>')
    return f'<ul class="sources">{"".join(items)}</ul>' if items else ""


def gym_page(gid: str, g: dict, fids: list[str], atlas: dict, ranks: dict, research: dict, by_gym: dict) -> str:
    fighters = atlas["fighters"]
    names = [fighters[f]["name"] for f in fids]
    who = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
    n = len(fids)
    released = _month(atlas["meta"].get("released"))
    title = f"{g['name']}, {g['city']}: UFC fighters who train here — {SITE_NAME}"
    description = (f"{g['name']} in {_place(g)} is the training gym of {n} UFC-ranked fighter{'s' if n > 1 else ''}: "
                   f"{who}." + (f" Address: {g['address']}." if g.get("address") else ""))
    address = (f'<a class="address" href="{escape(_maps_url(g))}" target="_blank" rel="noopener">{escape(g["address"])}</a>'
               if g.get("address") else "")

    # A short summary written from the data: who trains here, which weight classes, where they're from.
    champs = [fighters[f]["name"] for f in fids if any(r == "Champion" for _, r in ranks.get(f, []))]
    divisions = sorted({d for f in fids for d, _ in ranks.get(f, []) if "Pound" not in d})
    nations = sorted({country_name(fighters[f].get("cc")) for f in fids if country_name(fighters[f].get("cc"))})
    if n == 1:
        f0 = fids[0]
        intro = (f"{escape(g['name'])} is the gym of one fighter in the UFC rankings released {released}: "
                 f'<a href="/fighters/{f0}/">{escape(names[0])}</a>, {escape(_rank_phrase(ranks.get(f0, [])))}.')
    else:
        intro = f"{n} fighters in the UFC rankings released {released} train at {escape(g['name'])}"
        intro += (f", including {'champions' if len(champs) > 1 else 'champion'} {escape(_join(champs))}." if champs else ".")
        if len(divisions) > 1:
            intro += f" Between them they are ranked in {len(divisions)} weight classes: {escape(_join(divisions))}."
        if nations:
            intro += f" They fight for {escape(_join([_country(c) for c in nations]))}."
    intro = f"<p>{intro} The gym is in {escape(_place(g))}.</p>"

    roster = []
    for f in fids:
        excerpt = _first_sentences(_evidence(research.get(f)))
        roster.append(f'<li><div class="who"><a href="/fighters/{f}/"><b>{escape(fighters[f]["name"])}</b></a>'
                      f'<span>{escape(_rank_text(ranks.get(f, [])))}</span></div>'
                      + (f"<p>{escape(excerpt)}</p>" if excerpt else "") + "</li>")
    visitors = [fid for fid, f in fighters.items() if f.get("gym") != gid and any(a.get("gym") == gid for a in f.get("also", []))]
    visiting = ""
    if visitors:
        visiting = ("<h2>Also trains here</h2><p>Ranked fighters based at another gym who also train or camp at "
                    f"{escape(g['name'])}:</p><ul class=\"list\">"
                    + "".join(_fighter_li(v, fighters[v], ranks.get(v, []), atlas["gyms"].get(fighters[v].get("gym"))) for v in visitors)
                    + "</ul>")
    nearby = sorted((o for o, og in atlas["gyms"].items() if o != gid and og.get("cc") == g.get("cc") and by_gym.get(o)),
                    key=lambda o: (atlas["gyms"][o].get("city") != g.get("city"), -len(by_gym[o]), atlas["gyms"][o]["name"]))[:8]
    others = ""
    if nearby:
        others = (f"<h2>Other gyms in {escape(g.get('country') or 'the same country')}</h2><ul class=\"list\">"
                  + "".join(f'<li><a href="/gyms/{o}/"><b>{escape(atlas["gyms"][o]["name"])}</b></a>'
                            f'<span>{escape(atlas["gyms"][o].get("city") or "")} · {len(by_gym[o])} ranked</span></li>' for o in nearby)
                  + "</ul>")
    body = f"""  <h1>{escape(g['name'])}</h1>
  <p class="lead">{escape(_place(g))}</p>
  {address}
  <p><a class="cta" href="/#gym={gid}">Open on the map</a></p>
  {intro}
  <h2>Ranked fighters who train here ({n})</h2>
  <ul class="list roster">
    {"".join(roster)}
  </ul>
  {visiting}
  {others}
  <p class="note">Each fighter's gym is researched from fight-camp coverage, interviews and fighter profiles, and
    the sources are listed on the fighter's page. <a href="/about.html">How the data is made</a> ·
    <a href="https://github.com/Brettzim/ufc_gyms_map/issues/new?title={quote('Correction: ' + g['name'])}" rel="nofollow">Suggest a correction</a></p>"""
    ld = [{"@context": "https://schema.org", **_gym_ld(gid, g)},
          _breadcrumbs((SITE_NAME, "/"), ("Gyms", "/gyms/"), (g["name"], f"/gyms/{gid}/"))]
    return _page(f"/gyms/{gid}/", title, description, '<a href="/gyms/">Gyms</a>', body, ld)


def fighter_page(fid: str, f: dict, atlas: dict, ranks: dict, by_gym: dict, research: dict) -> str:
    gid = f.get("gym")
    g = atlas["gyms"].get(gid) if gid else None
    rank = _rank_text(ranks.get(fid, []))
    r = research.get(fid) or {}
    if g:
        title = f"Where {f['name']} trains: {g['name']} — {SITE_NAME}"
        description = (f"{f['name']} ({rank}) trains at {g['name']} in {_place(g)}."
                       + (f" Address: {g['address']}." if g.get("address") else ""))
    else:
        title = f"{f['name']}: training gym — {SITE_NAME}"
        description = f"{f['name']} ({rank}). Training gym not confirmed yet."
    facts = []
    if f.get("record"):
        facts.append(f"Record <b>{escape(f['record'])}</b>")
    if f.get("next"):
        facts.append(f"Next <b>{escape(f['next']['event'])}</b>"
                     + (f" vs {escape(f['next']['opponent'])}" if f["next"].get("opponent") else ""))
    elif f.get("last"):
        facts.append(f"Last <b>{escape(f['last'].get('result') or '')}</b>"
                     + (f" vs {escape(f['last']['opponent'])}" if f["last"].get("opponent") else "")
                     + (f" at {escape(f['last']['event'])}" if f["last"].get("event") else ""))
    also = [(f'<a href="/gyms/{a["gym"]}/">{escape(a["name"])}</a>' if a.get("gym") in atlas["gyms"] else escape(a["name"]))
            for a in f.get("also", [])]
    links = [f'<a href="{escape(u)}" target="_blank" rel="noopener">{label}</a>'
             for u, label in ((f.get("ufc"), "UFC.com profile"), (f.get("tap"), "Tapology record")) if u]
    mates = [m for m in by_gym.get(gid, []) if m != fid]
    if g:
        gym_block = f"""<div class="card">
    <span class="label">Trains at</span>
    <a class="gym" href="/gyms/{gid}/">{escape(g['name'])}</a>
    <span>{escape(_place(g))}</span>
    {f'<a class="address" href="{escape(_maps_url(g))}" target="_blank" rel="noopener">{escape(g["address"])}</a>' if g.get("address") else ""}
  </div>"""
    else:
        gym_block = '<div class="card"><span class="label">Trains at</span><span>Not confirmed yet</span></div>'

    # A summary from the data, then the research behind the gym: what the sources say, when, and how sure.
    nation = country_name(f.get("cc")) if f.get("cc") else ""
    intro = (f"{escape(f['name'])} is {escape(_rank_phrase(ranks.get(fid, [])))} in the UFC rankings released "
             f"{_month(atlas['meta'].get('released'))}" + (f", fighting for {escape(_country(nation))}." if nation else "."))
    if g:
        intro += f" {escape(f['name'])}'s gym is {escape(g['name'])} in {escape(_place(g))}"
        intro += f", home to {len(mates)} other ranked fighter{'s' if len(mates) != 1 else ''}." if mates else "."
    evidence = _evidence(r)
    if evidence:
        day = (r.get("as_of") or r.get("researched_at")) if r.get("method") == "manual" else (r.get("researched_at") or r.get("as_of"))
        checked = " · ".join(x for x in (f"Last checked {_month(day)}" if _month(day) else "",
                                         f"Confidence: {CONFIDENCE[r['confidence']]}" if r.get("confidence") in CONFIDENCE else "") if x)
        research_block = f"""<h2>How we know</h2>
  <p>{escape(evidence)}</p>
  {f'<p class="checked">{checked}</p>' if checked else ""}
  {_sources(r)}"""
    elif g:
        research_block = """<h2>How we know</h2>
  <p>This gym comes from the atlas's original dataset and hasn't yet been re-checked against current sources.
    If you know where this fighter trains now, please suggest a correction below.</p>"""
    else:
        research_block = ""
    body = f"""  <h1>{escape(f['name'])}</h1>
  <p class="lead">{escape(rank)}{f' · {escape(nation)}' if nation else ""}</p>
  {gym_block}
  <p>{intro}</p>
  {f'<p>Also trains at {" · ".join(also)}</p>' if also else ""}
  {f'<p class="facts">{" · ".join(facts)}</p>' if facts else ""}
  <p><a class="cta" href="/#{f'gym={gid}&amp;' if g else ''}fighter={fid}">Open on the map</a>{" · " + " · ".join(links) if links else ""}</p>
  {research_block}
  {f'<h2>Ranked teammates at {escape(g["name"])}</h2><ul class="list">' + "".join(_fighter_li(m, atlas["fighters"][m], ranks.get(m, []), None) for m in mates) + "</ul>" if mates else ""}
  <p class="note"><a href="/about.html">How the data is made</a> ·
    <a href="https://github.com/Brettzim/ufc_gyms_map/issues/new?title={quote('Correction: ' + f['name'])}" rel="nofollow">Suggest a correction</a></p>"""
    person = {"@context": "https://schema.org", "@type": "Person", "name": f["name"], "url": f"{SITE_URL}/fighters/{fid}/",
              "jobTitle": "Mixed martial artist", "sameAs": [u for u in (f.get("ufc"), f.get("tap")) if u]}
    if nation:
        person["nationality"] = {"@type": "Country", "name": nation}
    if g:
        person["affiliation"] = _gym_ld(gid, g)
    ld = [person, _breadcrumbs((SITE_NAME, "/"), ("Fighters", "/fighters/"), (f["name"], f"/fighters/{fid}/"))]
    return _page(f"/fighters/{fid}/", title, description, '<a href="/fighters/">Fighters</a>', body, ld)


def gyms_index(atlas: dict, by_gym: dict) -> str:
    countries: dict[str, list[str]] = {}
    for gid, g in atlas["gyms"].items():
        countries.setdefault(g.get("country") or "Other", []).append(gid)
    order = sorted(countries, key=lambda c: (-sum(len(by_gym.get(gid, [])) for gid in countries[c]), c))
    sections = []
    for c in order:
        gids = sorted(countries[c], key=lambda gid: (-len(by_gym.get(gid, [])), atlas["gyms"][gid]["name"]))
        items = "".join(
            f'<li><a href="/gyms/{gid}/"><b>{escape(atlas["gyms"][gid]["name"])}</b></a>'
            f'<span>{escape(atlas["gyms"][gid].get("city") or "")} · {len(by_gym.get(gid, []))} ranked</span></li>'
            for gid in gids)
        sections.append(f"<h2>{escape(c)}</h2><ul class=\"list\">{items}</ul>")
    n = len(atlas["gyms"])
    most = max(countries, key=lambda c: (len(countries[c]), c))
    top = sorted(atlas["gyms"], key=lambda gid: (-len(by_gym.get(gid, [])), atlas["gyms"][gid]["name"]))[:5]
    top_text = ("The gyms with the most ranked fighters are "
                + _join([f'<a href="/gyms/{gid}/">{escape(atlas["gyms"][gid]["name"])}</a> ({len(by_gym.get(gid, []))})' for gid in top])
                + f". {escape(most)} has the most gyms on the list, {len(countries[most])} of them.")
    body = f"""  <h1>MMA gyms of UFC-ranked fighters</h1>
  <p class="lead">All {n} gyms where the UFC's champions and top-15 ranked fighters train, by country.
    <a href="/">See them on the map</a>.</p>
  <p>{top_text}</p>
  {"".join(sections)}"""
    title = f"MMA gyms of the UFC's ranked fighters, by country — {SITE_NAME}"
    description = f"Every gym where a UFC champion or top-15 ranked fighter trains: {n} gyms in {len(countries)} countries, with addresses and the fighters at each."
    ld = [_breadcrumbs((SITE_NAME, "/"), ("Gyms", "/gyms/"))]
    return _page("/gyms/", title, description, '<span>Gyms</span>', body, ld, ads=False)


def fighters_index(atlas: dict, ranks: dict) -> str:
    sections = []
    for d in atlas["divisions"]:
        items = "".join(
            f'<li><a href="/fighters/{r["f"]}/"><b>{escape(atlas["fighters"][r["f"]]["name"])}</b></a>'
            f'<span>{"Champion" if r["r"] == "C" else "#" + r["r"]}'
            + (f' · {escape(atlas["gyms"][atlas["fighters"][r["f"]]["gym"]]["name"])}'
               if atlas["fighters"][r["f"]].get("gym") in atlas["gyms"] else "")
            + "</span></li>"
            for r in d["ranks"] if r["f"] in atlas["fighters"])
        sections.append(f"<h2>{escape(d['name'])}</h2><ul class=\"list\">{items}</ul>")
    body = f"""  <h1>Where UFC-ranked fighters train</h1>
  <p class="lead">Every UFC champion and top-15 ranked fighter and their gym, by weight class.
    <a href="/">See them on the map</a>.</p>
  {"".join(sections)}"""
    title = f"Where every UFC-ranked fighter trains, by weight class — {SITE_NAME}"
    description = f"The gyms of all {len(atlas['fighters'])} UFC champions and top-15 ranked fighters, by weight class."
    ld = [_breadcrumbs((SITE_NAME, "/"), ("Fighters", "/fighters/"))]
    return _page("/fighters/", title, description, '<span>Fighters</span>', body, ld, ads=False)


def sitemap(atlas: dict) -> str:
    day = (atlas["meta"].get("generated_at") or "")[:10]
    paths = ["/", "/gyms/", "/fighters/"] + [f"/gyms/{g}/" for g in sorted(atlas["gyms"])] \
        + [f"/fighters/{f}/" for f in sorted(atlas["fighters"])]
    urls = "".join(f"  <url><loc>{SITE_URL}{p}</loc>{f'<lastmod>{day}</lastmod>' if day else ''}</url>\n" for p in paths)
    urls += "".join(f"  <url><loc>{SITE_URL}/{p}</loc></url>\n" for p in ("about.html", "privacy.html"))
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'


def write_pages(atlas: dict, site_dir: Path = SITE_DIR, research: dict | None = None) -> int:
    """Rewrite every generated page from the atlas (and the research behind it). Returns the number of pages written."""
    if research is None:
        research = load_research()
    ranks = _ranks(atlas)
    by_gym: dict[str, list[str]] = {}
    for fid, f in atlas["fighters"].items():
        if f.get("gym") in atlas["gyms"]:
            by_gym.setdefault(f["gym"], []).append(fid)
    def best(fid: str) -> int:  # champions first, then by best rank
        return min((0 if r == "Champion" else int(r[1:])) for _, r in ranks.get(fid, [("", "#99")]))
    for fids in by_gym.values():
        fids.sort(key=lambda fid: (best(fid), atlas["fighters"][fid]["name"]))

    for name in GENERATED:
        shutil.rmtree(site_dir / name, ignore_errors=True)
    pages = {"gyms/index.html": gyms_index(atlas, by_gym), "fighters/index.html": fighters_index(atlas, ranks)}
    for gid, g in atlas["gyms"].items():
        pages[f"gyms/{gid}/index.html"] = gym_page(gid, g, by_gym.get(gid, []), atlas, ranks, research, by_gym)
    for fid, f in atlas["fighters"].items():
        pages[f"fighters/{fid}/index.html"] = fighter_page(fid, f, atlas, ranks, by_gym, research)
    for rel, html in pages.items():
        path = site_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
    (site_dir / "sitemap.xml").write_text(sitemap(atlas), encoding="utf-8")
    return len(pages)


if __name__ == "__main__":
    n = write_pages(read_json(ATLAS_PATH, None))
    print(f"[pages] {n} pages and sitemap.xml written")
