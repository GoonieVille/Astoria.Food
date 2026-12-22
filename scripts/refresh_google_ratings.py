#!/usr/bin/env python3
"""Refresh Google star ratings in data/google.json using the Google Places API (New).

Listings come from content/places/*.json (edited in Pages CMS); results are stored
by place id in data/google.json, which scripts/build_site.py merges into the site.

Run by the weekly GitHub Action (.github/workflows/refresh-ratings.yml).
Needs a GOOGLE_PLACES_API_KEY secret. Only the standard library is used.

- Listings without a google.placeId are looked up once by name ("<name>, Astoria, OR")
  and the place ID is saved, so later runs fetch that exact listing.
- To pin a listing manually, set its entry in data/google.json to {"placeId": "..."},
  or {"query": "Exact Google name"} to steer the name search.
- Set {"skip": true} to leave a listing alone.
"""
import datetime, json, os, pathlib, sys, urllib.request

KEY = os.environ.get("GOOGLE_PLACES_API_KEY")
ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "google.json"
TODAY = datetime.date.today().isoformat()
FIELDS = "id,displayName,rating,userRatingCount,googleMapsUri,shortFormattedAddress"
ASTORIA = {"circle": {"center": {"latitude": 46.1879, "longitude": -123.8313}, "radius": 15000.0}}


def call(url, body=None, mask=FIELDS):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                 method="POST" if body else "GET")
    req.add_header("X-Goog-Api-Key", KEY)
    req.add_header("X-Goog-FieldMask", mask)
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def lookup(listing, g):
    if g.get("placeId"):
        return call(f"https://places.googleapis.com/v1/places/{g['placeId']}")
    q = g.get("query") or f"{listing['name']}, {listing.get('address') or ''} Astoria, OR".replace(" ,", ",")
    res = call("https://places.googleapis.com/v1/places:searchText",
               {"textQuery": q, "locationBias": ASTORIA, "maxResultCount": 1},
               mask=",".join("places." + f for f in FIELDS.split(",")))
    places = res.get("places") or []
    return places[0] if places else None


def main():
    if not KEY:
        sys.exit("GOOGLE_PLACES_API_KEY is not set")
    data = json.loads(DATA.read_text()) if DATA.exists() else {}
    store = data.setdefault("places", {})
    changed = 0
    paths = sorted((ROOT / "content" / "places").glob("*.json"))
    for path in paths:
        pid = path.stem
        l = json.loads(path.read_text())
        l.setdefault("name", pid)
        g = store.get(pid) or {}
        if g.get("skip") or l.get("skip_google"):
            store.pop(pid, None) if l.get("skip_google") else None
            continue
        try:
            p = lookup(l, g)
        except Exception as e:  # keep going; one bad listing shouldn't stop the run
            print(f"! {l['name']}: {e}")
            continue
        if not p:
            print(f"? {l['name']}: no match — add a placeId for {pid} in data/google.json")
            continue
        new = {"placeId": p["id"], "rating": p.get("rating"), "count": p.get("userRatingCount"),
               "url": p.get("googleMapsUri"), "asOf": TODAY, "matchedName": p.get("displayName", {}).get("text"),
               "address": p.get("shortFormattedAddress")}
        if g.get("query"):
            new["query"] = g["query"]
        if new != {**g, "asOf": TODAY}:
            changed += 1
        store[pid] = new
        print(f"✓ {l['name']} → {new['matchedName']} {new['rating']}")
    data["ratingsUpdated"] = TODAY
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"{changed} listing(s) changed")


if __name__ == "__main__":
    main()

