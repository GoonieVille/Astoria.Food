"""Build data/trial.json from the Pages CMS content in content/.

- content/places/*.json: one file per place, with a list of visits.
- content/site.json: tagline, about, notes, skip list, More sections.
- Google/Yelp/Travelocity data, sections and the site title come from
  data/listings.json (kept up to date by the weekly ratings job), matched
  by file name (= listing id).

The newest visit is the one with the latest date; "Regularly" counts as
current; undated or unreadable dates fall back to list order (last wins).
Overall rating: food 40%, service 40%, other 20%, re-weighted over the
categories that were actually rated.
"""
import datetime
import glob
import json
import os
import re
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
WEIGHTS = {"food": 0.4, "service": 0.4, "other": 0.2}


def date_key(v):
    v = (v or "").strip()
    if re.fullmatch(r"regularly!?", v, re.I):
        return (9999, 12, 31)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", v)
    if m:
        return (int(m[3]), int(m[1]), int(m[2]))
    m = re.fullmatch(r"([A-Za-z]{3})[a-z]*\.?,?\s+(\d{4})", v)
    if m and m[1].lower() in MONTHS:
        return (int(m[2]), MONTHS.index(m[1].lower()) + 1, 0)
    return None


def stored_date(v):
    """Turn the editor's date text into the form index.html already understands."""
    v = (v or "").strip()
    if re.fullmatch(r"regularly!?", v, re.I):
        return "Regularly"
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", v)
    if m:
        try:
            return datetime.date(int(m[3]), int(m[1]), int(m[2])).isoformat()
        except ValueError:
            return v
    m = re.fullmatch(r"([A-Za-z]{3})[a-z]*\.?,?\s+(\d{4})", v)
    if m and m[1].lower() in MONTHS:
        return f"{m[2]}-{MONTHS.index(m[1].lower()) + 1:02d}"
    return v or None


def num(x):
    try:
        n = float(x)
        return n if 1 <= n <= 5 else None
    except (TypeError, ValueError):
        return None


def mine(v):
    scores = {k: num(v.get(k)) for k in WEIGHTS}
    rated = {k: s for k, s in scores.items() if s is not None}
    if not rated:
        return None
    total = sum(WEIGHTS[k] for k in rated)
    out = {"overall": round(sum(s * WEIGHTS[k] for k, s in rated.items()) / total, 1)}
    for k in WEIGHTS:
        if scores[k] is not None:
            out[k] = scores[k]
        note = (v.get(f"{k}_note") or "").strip()
        if note:
            out[f"{k}Note"] = note
    if scores["other"] is not None or (v.get("other_note") or "").strip():
        out["otherLabel"] = (v.get("other_label") or "").strip() or "Other"
    return out


def main():
    base = json.load(open(os.path.join(ROOT, "data/listings.json")))
    old = {l["id"]: l for l in base["listings"]}
    site = json.load(open(os.path.join(ROOT, "content/site.json")))
    listings = []
    for path in sorted(glob.glob(os.path.join(ROOT, "content/places/*.json"))):
        pid = os.path.splitext(os.path.basename(path))[0]
        p = json.load(open(path))
        visits = [v for v in (p.get("visits") or []) if any((str(x or "").strip()) for x in v.values())]
        order = sorted(range(len(visits)), key=lambda i: (date_key(visits[i].get("visited")) or (0, 0, 0), i), reverse=True)
        visits = [visits[i] for i in order]
        L = {"id": pid, "name": p.get("name") or pid, "section": p.get("section") or "food"}
        if p.get("kind"):
            L["kind"] = p["kind"]
        if visits:
            latest = visits[0]
            L["status"] = "reviewed" if (latest.get("visited") or "").strip() else "initial"
            L["review"] = (latest.get("review") or "").strip()
            lv = stored_date(latest.get("visited"))
            if lv:
                L["lastVisited"] = lv
            m = mine(latest)
            if m:
                L["mine"] = m
            L["visits"] = [dict({k: val for k, val in v.items() if val not in (None, "")}, visited=(v.get("visited") or "").strip()) for v in visits]
        else:
            L["status"] = "unreviewed"
        for k in ("website", "address"):
            if p.get(k):
                L[k] = p[k]
        if p.get("featured"):
            L["featured"] = True
        o = old.get(pid, {})
        for k in ("google", "yelp", "travelocity"):
            if o.get(k):
                L[k] = o[k]
        listings.append(L)
    out = {
        "site": {
            "title": base["site"].get("title", "Astoria.food"),
            "tagline": site.get("tagline") or base["site"].get("tagline"),
            "updated": datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat(),
        },
        "sections": base["sections"],
        "listings": listings,
        "about": [x for x in site.get("about") or [] if x and x.strip()],
        "notes": [x for x in site.get("notes") or [] if x and x.strip()],
        "skip": [s for s in site.get("skip") or [] if s.get("name")],
        "more": [],
    }
    for b in site.get("more") or []:
        blk = {"heading": b.get("heading", "")}
        if b.get("sub"):
            blk["sub"] = True
        paras = [x for x in b.get("paragraphs") or [] if x and x.strip()]
        items = [x for x in b.get("items") or [] if x and x.strip()]
        if paras:
            blk["paragraphs"] = paras
        if items:
            blk["items"] = items
        out["more"].append(blk)
    path = os.path.join(ROOT, "data/trial.json")
    new = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
    prev = open(path).read() if os.path.exists(path) else ""
    strip = lambda s: re.sub(r'"updated": "[^"]*"', "", s)
    if strip(prev) != strip(new):
        open(path, "w").write(new)
        print(f"wrote data/trial.json ({len(listings)} places)")
    else:
        print("no changes")


if __name__ == "__main__":
    main()
