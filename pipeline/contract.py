"""The shape of the files the site reads (site/data/atlas.json and fights.json).

app.js and web.js read these keys; renaming or dropping one would show as a blank map or Fight
Web, not as an error. The update checks the files against this before writing them, and so do the
tests, so a change on the Python side that the site doesn't expect fails the build instead.
"""

from __future__ import annotations

from typing import Any

_STR, _NUM, _LIST, _DICT = str, (int, float), list, dict

ATLAS = {"meta": _DICT, "divisions": _LIST, "p4p": _LIST, "fighters": _DICT, "gyms": _DICT,
         "nationalities": _DICT}
META = {"generated_at": _STR, "counts": _DICT}
COUNTS = ("fighters", "placed", "gyms", "countries", "nationalities")
DIVISION = {"id": _STR, "name": _STR, "short": _STR, "gender": _STR, "color": _STR, "ranks": _LIST}
P4P = {"id": _STR, "name": _STR, "ranks": _LIST}
RANK = {"f": _STR, "r": _STR}
FIGHTER = {"name": _STR}                       # always there
FIGHTER_OPTIONAL = {"cc": _STR, "record": _STR, "ufc": _STR, "tap": _STR, "last": _DICT,
                    "next": _DICT, "gym": _STR, "also": _LIST}
GYM = {"name": _STR, "city": _STR, "lat": _NUM, "lon": _NUM}
GYM_OPTIONAL = {"region": _STR, "country": _STR, "cc": _STR, "address": _STR}


def _keys(obj: Any, need: dict, where: str, optional: dict | None = None) -> list[str]:
    if not isinstance(obj, dict):
        return [f"{where}: not an object"]
    out = [f"{where}: missing {k}" for k in need if k not in obj]
    for k, t in {**need, **(optional or {})}.items():
        if k in obj and not isinstance(obj[k], t):
            out.append(f"{where}.{k}: wrong type ({type(obj[k]).__name__})")
    return out


def check_atlas(atlas: dict) -> list[str]:
    """Problems with atlas.json's shape (empty if none)."""
    p = _keys(atlas, ATLAS, "atlas")
    if p:
        return p
    p += _keys(atlas["meta"], META, "meta")
    p += [f"meta.counts: missing {k}" for k in COUNTS if k not in atlas["meta"].get("counts", {})]
    for d in atlas["divisions"]:
        p += _keys(d, DIVISION, f"division {d.get('id')}")
        for r in d.get("ranks", []):
            p += _keys(r, RANK, f"division {d.get('id')} rank")
    for d in atlas["p4p"]:
        p += _keys(d, P4P, f"p4p {d.get('id')}")
        for r in d.get("ranks", []):
            p += _keys(r, RANK, f"p4p {d.get('id')} rank")
    for fid, f in atlas["fighters"].items():
        p += _keys(f, FIGHTER, f"fighter {fid}", FIGHTER_OPTIONAL)
        if f.get("gym") is not None and f["gym"] not in atlas["gyms"]:
            p.append(f"fighter {fid}: gym {f['gym']} not in gyms")
    for gid, g in atlas["gyms"].items():
        p += _keys(g, GYM, f"gym {gid}", GYM_OPTIONAL)
    ranked = {r["f"] for d in atlas["divisions"] + atlas["p4p"] for r in d.get("ranks", []) if "f" in r}
    p += [f"ranked fighter {fid} missing from fighters" for fid in sorted(ranked - set(atlas["fighters"]))]
    return p[:20]


def check_fights(data: dict) -> list[str]:
    """Problems with fights.json's shape (empty if none)."""
    p = _keys(data, {"fights": _DICT, "others": _DICT}, "fights.json")
    if p:
        return p
    for fid, rows in data["fights"].items():
        for row in rows:
            if not (isinstance(row, list) and len(row) == 5 and all(isinstance(x, str) for x in row)):
                p.append(f"fights {fid}: a row is not [result, opponent, method, event, date]")
                break
    return p[:20]
