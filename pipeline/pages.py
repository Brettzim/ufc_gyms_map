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
import shutil
from html import escape
from pathlib import Path
from urllib.parse import quote

from .common import ATLAS_PATH, SITE_DIR, country_name, read_json, slugify
from .monetization import ad_unit_html, link_for, load_monetization, normalize, offers_html

SITE_URL = "https://fightcampfinder.org"
SITE_NAME = "MMA Gym Atlas"
# Auto ads / site verification. Explicit units are controlled by site/data/monetization.json.
ADSENSE = ('<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?'
           'client=ca-pub-3050085117145274" crossorigin="anonymous"></script>')
GENERATED = ("gyms", "fighters")  # directories this module owns and rewrites in full


def _ranks(atlas: dict) -> dict[str, list[tuple[str, str, str]]]:
    """fighter id -> [(division id, division name, "Champion" | "#3"), ...], weight classes first, then P4P."""
    out: dict[str, list[tuple[str, str, str]]] = {}
    for d in atlas["divisions"] + atlas.get("p4p", []):
        for r in d["ranks"]:
            out.setdefault(r["f"], []).append((d["id"], d["name"], "Champion" if r["r"] == "C" else f"#{r['r']}"))
    return out


def _rank_text(ranks: list[tuple[str, str, str]]) -> str:
    return " · ".join(f"{name} {label}" for _, name, label in ranks)


def _division_links(ranks: list[tuple[str, str, str]]) -> str:
    return " · ".join(f'<a href="/fighters/#{escape(did)}">{escape(name)}</a>' for did, name, _ in ranks)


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


def _page(path: str, title: str, description: str, crumbs: str, body: str, ld: list[dict], ad: str = "") -> str:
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
  {ADSENSE}
</head>
<body class="page">
<main>
  <nav class="crumbs" aria-label="Breadcrumb"><a href="/">{SITE_NAME}</a><span aria-hidden="true"> › </span>{crumbs}</nav>
{body}
  {ad}
  <footer><a href="/">Map</a> · <a href="/gyms/">All gyms</a> · <a href="/fighters/">Fighters</a> · <a href="/about.html">About &amp; data</a> · <a href="/privacy.html">Privacy &amp; disclosure</a></footer>
</main>
</body>
</html>
"""


def _fighter_li(fid: str, f: dict, ranks: list, gym: dict | None) -> str:
    sub = escape(_rank_text(ranks)) + (f" · {escape(gym['name'])}" if gym else "")
    return f'<li><a href="/fighters/{fid}/"><b>{escape(f["name"])}</b></a><span>{sub}</span></li>'


def gym_page(gid: str, g: dict, fids: list[str], atlas: dict, ranks: dict, config: dict, ad: str) -> str:
    names = [atlas["fighters"][f]["name"] for f in fids]
    who = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
    n = len(fids)
    title = f"{g['name']}, {g['city']}: UFC fighters who train here — {SITE_NAME}"
    description = (f"{g['name']} in {_place(g)} is the training gym of {n} UFC-ranked fighter{'s' if n > 1 else ''}: "
                   f"{who}." + (f" Address: {g['address']}." if g.get("address") else ""))
    address = (f'<a class="address" href="{escape(_maps_url(g))}" target="_blank" rel="noopener">{escape(g["address"])}</a>'
               if g.get("address") else "")
    country = g.get("country")
    more = (f'<p class="seealso"><a href="/gyms/#{escape(slugify(country))}">More gyms in {escape(country)}</a></p>'
            if country else "")
    gear = offers_html([link_for("gear", config, gym=g["name"])])
    body = f"""  <h1>{escape(g['name'])}</h1>
  <p class="lead">{escape(_place(g))}</p>
  {address}
  <p><a class="cta" href="/#gym={gid}">Open on the map</a></p>
  {gear}
  {more}
  <h2>Ranked fighters who train here ({n})</h2>
  <ul class="list">
    {"".join(_fighter_li(f, atlas["fighters"][f], ranks.get(f, []), None) for f in fids)}
  </ul>
  <p class="note">Gyms are researched from fight-camp coverage, interviews and fighter profiles.
    <a href="/about.html">How the data is made</a> ·
    <a href="https://github.com/Brettzim/ufc_gyms_map/issues/new?title={quote('Correction: ' + g['name'])}" rel="nofollow">Suggest a correction</a></p>"""
    ld = [{"@context": "https://schema.org", **_gym_ld(gid, g)},
          _breadcrumbs((SITE_NAME, "/"), ("Gyms", "/gyms/"), (g["name"], f"/gyms/{gid}/"))]
    return _page(f"/gyms/{gid}/", title, description, '<a href="/gyms/">Gyms</a>', body, ld, ad)


def fighter_page(fid: str, f: dict, atlas: dict, ranks: dict, by_gym: dict, config: dict, ad: str) -> str:
    gid = f.get("gym")
    g = atlas["gyms"].get(gid) if gid else None
    rank = _rank_text(ranks.get(fid, []))
    if g:
        title = f"Where {f['name']} trains: {g['name']} — {SITE_NAME}"
        description = (f"{f['name']} ({rank}) trains at {g['name']} in {_place(g)}."
                       + (f" Address: {g['address']}." if g.get("address") else ""))
    else:
        title = f"{f['name']}: training gym — {SITE_NAME}"
        description = f"{f['name']} ({rank}). Training gym not confirmed yet."
    nxt = f.get("next") or {}
    if nxt.get("event"):
        description += f" Next: {nxt['event']}" + (f" vs {nxt['opponent']}." if nxt.get("opponent") else ".")
    offers = offers_html([
        link_for("watch", config, event=nxt.get("event") or "", opponent=nxt.get("opponent") or "", fighter=f["name"]),
        link_for("tickets", config, event=nxt.get("event") or "", opponent=nxt.get("opponent") or "", fighter=f["name"]),
    ]) if nxt.get("event") else ""
    divisions = _division_links(ranks.get(fid, []))
    facts = []
    if f.get("record"):
        facts.append(f"Record <b>{escape(f['record'])}</b>")
    if f.get("next"):
        facts.append(f"Next <b>{escape(f['next']['event'])}</b>"
                     + (f" vs {escape(f['next']['opponent'])}" if f["next"].get("opponent") else ""))
    elif f.get("last"):
        facts.append(f"Last <b>{escape(f['last'].get('result') or '')}</b>"
                     + (f" vs {escape(f['last']['opponent'])}" if f["last"].get("opponent") else ""))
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
    body = f"""  <h1>{escape(f['name'])}</h1>
  <p class="lead">{escape(rank)}{f' · {escape(country_name(f["cc"]) or "")}' if f.get("cc") else ""}</p>
  {gym_block}
  {f'<p>Also trains at {" · ".join(also)}</p>' if also else ""}
  {f'<p class="facts">{" · ".join(facts)}</p>' if facts else ""}
  {offers}
  {f'<p class="seealso">{divisions}</p>' if divisions else ""}
  <p><a class="cta" href="/#{f'gym={gid}&amp;' if g else ''}fighter={fid}">Open on the map</a>{" · " + " · ".join(links) if links else ""}</p>
  {f'<h2>Ranked teammates at {escape(g["name"])}</h2><ul class="list">' + "".join(_fighter_li(m, atlas["fighters"][m], ranks.get(m, []), None) for m in mates) + "</ul>" if mates else ""}
  <p class="note"><a href="/about.html">How the data is made</a> ·
    <a href="https://github.com/Brettzim/ufc_gyms_map/issues/new?title={quote('Correction: ' + f['name'])}" rel="nofollow">Suggest a correction</a></p>"""
    person = {"@context": "https://schema.org", "@type": "Person", "name": f["name"], "url": f"{SITE_URL}/fighters/{fid}/",
              "jobTitle": "Mixed martial artist", "sameAs": [u for u in (f.get("ufc"), f.get("tap")) if u]}
    if f.get("cc") and country_name(f["cc"]):
        person["nationality"] = {"@type": "Country", "name": country_name(f["cc"])}
    if g:
        person["affiliation"] = _gym_ld(gid, g)
    ld = [person, _breadcrumbs((SITE_NAME, "/"), ("Fighters", "/fighters/"), (f["name"], f"/fighters/{fid}/"))]
    return _page(f"/fighters/{fid}/", title, description, '<a href="/fighters/">Fighters</a>', body, ld, ad)


def gyms_index(atlas: dict, by_gym: dict, ad: str) -> str:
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
        sections.append(f'<h2 id="{escape(slugify(c))}">{escape(c)}</h2><ul class="list">{items}</ul>')
    n = len(atlas["gyms"])
    body = f"""  <h1>MMA gyms of UFC-ranked fighters</h1>
  <p class="lead">All {n} gyms where the UFC's champions and top-15 ranked fighters train, by country.
    <a href="/">See them on the map</a>.</p>
  {"".join(sections)}"""
    title = f"MMA gyms of the UFC's ranked fighters, by country — {SITE_NAME}"
    description = f"Every gym where a UFC champion or top-15 ranked fighter trains: {n} gyms in {len(countries)} countries, with addresses and the fighters at each."
    ld = [_breadcrumbs((SITE_NAME, "/"), ("Gyms", "/gyms/"))]
    return _page("/gyms/", title, description, '<span>Gyms</span>', body, ld, ad)


def fighters_index(atlas: dict, ranks: dict, ad: str) -> str:
    sections = []
    for d in atlas["divisions"]:
        items = "".join(
            f'<li><a href="/fighters/{r["f"]}/"><b>{escape(atlas["fighters"][r["f"]]["name"])}</b></a>'
            f'<span>{"Champion" if r["r"] == "C" else "#" + r["r"]}'
            + (f' · {escape(atlas["gyms"][atlas["fighters"][r["f"]]["gym"]]["name"])}'
               if atlas["fighters"][r["f"]].get("gym") in atlas["gyms"] else "")
            + "</span></li>"
            for r in d["ranks"] if r["f"] in atlas["fighters"])
        sections.append(f'<h2 id="{escape(d["id"])}">{escape(d["name"])}</h2><ul class="list">{items}</ul>')
    for p in atlas.get("p4p", []):
        items = "".join(
            f'<li><a href="/fighters/{r["f"]}/"><b>{escape(atlas["fighters"][r["f"]]["name"])}</b></a>'
            f'<span>{"Champion" if r["r"] == "C" else "#" + r["r"]}</span></li>'
            for r in p["ranks"] if r["f"] in atlas["fighters"])
        if items:
            sections.append(f'<h2 id="{escape(p["id"])}">{escape(p["name"])}</h2><ul class="list">{items}</ul>')
    body = f"""  <h1>Where UFC-ranked fighters train</h1>
  <p class="lead">Every UFC champion and top-15 ranked fighter and their gym, by weight class.
    <a href="/">See them on the map</a>.</p>
  {"".join(sections)}"""
    title = f"Where every UFC-ranked fighter trains, by weight class — {SITE_NAME}"
    description = f"The gyms of all {len(atlas['fighters'])} UFC champions and top-15 ranked fighters, by weight class."
    ld = [_breadcrumbs((SITE_NAME, "/"), ("Fighters", "/fighters/"))]
    return _page("/fighters/", title, description, '<span>Fighters</span>', body, ld, ad)


def sitemap(atlas: dict) -> str:
    day = (atlas["meta"].get("generated_at") or "")[:10]
    paths = ["/", "/gyms/", "/fighters/"] + [f"/gyms/{g}/" for g in sorted(atlas["gyms"])] \
        + [f"/fighters/{f}/" for f in sorted(atlas["fighters"])]
    urls = "".join(f"  <url><loc>{SITE_URL}{p}</loc>{f'<lastmod>{day}</lastmod>' if day else ''}</url>\n" for p in paths)
    urls += "".join(f"  <url><loc>{SITE_URL}/{p}</loc></url>\n" for p in ("about.html", "privacy.html"))
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'


def write_pages(atlas: dict, site_dir: Path = SITE_DIR, monetization: dict | None = None) -> int:
    """Rewrite every generated page from the atlas. Returns the number of pages written."""
    config = load_monetization() if monetization is None else normalize(monetization)
    ad = ad_unit_html("page", config)
    ranks = _ranks(atlas)
    by_gym: dict[str, list[str]] = {}
    for fid, f in atlas["fighters"].items():
        if f.get("gym") in atlas["gyms"]:
            by_gym.setdefault(f["gym"], []).append(fid)
    def best(fid: str) -> int:  # champions first, then by best rank
        return min((0 if label == "Champion" else int(label[1:]))
                   for *_, label in ranks.get(fid, [("", "", "#99")]))
    for fids in by_gym.values():
        fids.sort(key=lambda fid: (best(fid), atlas["fighters"][fid]["name"]))

    for name in GENERATED:
        shutil.rmtree(site_dir / name, ignore_errors=True)
    pages = {"gyms/index.html": gyms_index(atlas, by_gym, ad), "fighters/index.html": fighters_index(atlas, ranks, ad)}
    for gid, g in atlas["gyms"].items():
        pages[f"gyms/{gid}/index.html"] = gym_page(gid, g, by_gym.get(gid, []), atlas, ranks, config, ad)
    for fid, f in atlas["fighters"].items():
        pages[f"fighters/{fid}/index.html"] = fighter_page(fid, f, atlas, ranks, by_gym, config, ad)
    for rel, html in pages.items():
        path = site_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
    (site_dir / "sitemap.xml").write_text(sitemap(atlas), encoding="utf-8")
    return len(pages)


if __name__ == "__main__":
    n = write_pages(read_json(ATLAS_PATH, None))
    print(f"[pages] {n} pages and sitemap.xml written")
