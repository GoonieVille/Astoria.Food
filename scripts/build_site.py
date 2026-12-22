"""Build the site's data from the Pages CMS content.

Inputs (all edited in Pages CMS)
- content/places/*.json    one file per place, with a list of visits
- content/shopping/*.json  one file per shop (same fields)
- content/skip/*.json      one file per place to skip (same fields)
- content/header.json      tagline, intro, About text, show_ratings
- content/sections.json    per section: publish switch and optional intro text
- content/more/*.json      Things to do (with sub-sections), More in the area,
                           events, Astoria in the media
- data/google.json       Google ratings by place id (kept up to date by the weekly job)

Outputs
- data/site.json     what astoria.food shows. Personal ratings are left out
                     unless show_ratings is on in Site pages.
- data/preview.json  the same, always with personal ratings (trial.html / place.html?preview=1)

It also stamps a "posted" date (today, Pacific time) on any visit that doesn't
have one yet and saves that back into the place's file, so each review knows
when it went up.

The newest visit is the one posted most recently (so a new visit always wins,
even over an older "Regularly"); on the same day, the one added later wins.
A new visit saved without a date gets today's date as its visit date.
Overall rating: food 40%, service 40%, other 20%, re-weighted over the
categories that were actually rated.

site.updated changes only when the content changes (not when Google ratings do).
"""
import copy
import datetime
import glob
import json
import os
import re
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
WEIGHTS = {"food": 0.4, "service": 0.4, "other": 0.2}
SECTIONS = [
    {"id": "food", "name": "Food"},
    {"id": "coffee", "name": "Coffee"},
    {"id": "beer", "name": "Beer & Cider"},
    {"id": "wine", "name": "Wine"},
    {"id": "cocktails", "name": "Cocktails"},
    {"id": "stay", "name": "Places to Stay"},
]


def p(*parts):
    return os.path.join(ROOT, *parts)


def load(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def dump(path, data):
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    old = open(path).read() if os.path.exists(path) else None
    if old != text:
        with open(path, "w") as f:
            f.write(text)
        return True
    return False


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
    """Editor's date text -> the form the pages understand (YYYY-MM-DD, YYYY-MM, Regularly)."""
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


def web_photo(src):
    """Make a 1400px-wide JPEG copy of an uploaded photo for the site; return its URL path.

    Falls back to the original if Pillow isn't installed or the file is missing.
    """
    rel = src.lstrip("/")
    full = p(rel)
    if not os.path.exists(full):
        return src
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return src
    base = os.path.splitext(os.path.basename(rel))[0]
    out_rel = f"images/web/{base}.jpg"
    out = p(out_rel)
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(full):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with Image.open(full) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1400, 1400))
            im.save(out, "JPEG", quality=82, progressive=True)
    return "/" + out_rel


def has_content(v):
    return any(str(x or "").strip() for k, x in v.items() if k != "posted")


PLACE_SECTIONS = ("food", "coffee", "beer", "wine", "cocktails", "stay")
ALL_SECTIONS = PLACE_SECTIONS + ("shopping", "skip")
DEFAULT_SECTION = {"places": "food", "shopping": "shopping", "skip": "skip"}


def build_entries(folder, google, touched, seen):
    """Read one table (places, skip or shopping), stamp new visits, fill the
    read-only columns, and return entry dicts for the site. Where an entry shows
    is decided by its "sections" tags, not by which table it's in."""
    out = []
    for path in sorted(glob.glob(p("content", folder, "*.json"))):
        pid = os.path.splitext(os.path.basename(path))[0]
        uid = pid if pid not in seen else f"{folder}-{pid}"
        seen.add(uid)
        place = load(path)
        dirty = False
        tags = place.get("sections")
        if isinstance(tags, str):
            tags = [tags]
        tags = [t for t in (tags or []) if t in ALL_SECTIONS] or [DEFAULT_SECTION[folder]]
        # Stamp new visits with the date they were posted.
        for v in place.get("visits") or []:
            if has_content(v) and not (v.get("posted") or "").strip():
                v["posted"] = TODAY
                # A new visit with no date counts as a visit today.
                if not (v.get("visited") or "").strip():
                    y, m, d = TODAY.split("-")
                    v["visited"] = f"{int(m)}/{int(d)}/{y}"
                dirty = True
        # Fill in a missing address from Google (once; edit it in the CMS if it's wrong).
        gaddr = ((google.get(pid) or {}).get("address") or "").strip()
        if gaddr and not (place.get("address") or "").strip():
            place["address"] = re.sub(r",\s*Astoria(, OR)?$", "", gaddr)
            dirty = True
        visits = [v for v in (place.get("visits") or []) if has_content(v)]
        # Newest = most recently posted; same day -> the one added later in the list.
        order = sorted(range(len(visits)), key=lambda i: (visits[i].get("posted") or "", i), reverse=True)
        visits = [visits[i] for i in order]
        # Read-only columns for the list views in Pages CMS (sortable text, newest = largest).
        cols = {
            "last_visited": (stored_date(visits[0].get("visited")) if visits else "") or "",
            "last_updated": max((v.get("posted") or "" for v in visits), default=""),
        }
        if any(place.get(k, "") != val for k, val in cols.items()):
            place.update(cols)
            dirty = True
        if dirty and dump(path, place):
            touched.append(f"{folder}/{pid}")
        L = {"id": uid, "name": place.get("name") or pid, "sections": tags}
        places_tags = [t for t in tags if t in PLACE_SECTIONS]
        if places_tags:
            L["section"] = places_tags[0]
        if place.get("kind"):
            L["kind"] = place["kind"]
        if visits:
            latest = visits[0]
            L["review"] = (latest.get("review") or "").strip()
            L["status"] = "reviewed" if (latest.get("visited") or "").strip() else "initial"
            lv = stored_date(latest.get("visited"))
            if lv:
                L["lastVisited"] = lv
            if latest.get("posted"):
                L["posted"] = latest["posted"]
            m = mine(latest)
            if m:
                L["mine"] = m
        else:
            L["status"] = "unreviewed"
        for k in ("website", "address", "photo_alt"):
            if (place.get(k) or "").strip():
                L[k] = place[k].strip()
        if (place.get("photo") or "").strip():
            L["photo"] = web_photo(place["photo"].strip())
        if place.get("featured"):
            L["featured"] = True
        if google.get(pid):
            L["google"] = google[pid]
        out.append(L)
    return out


def clean(xs):
    return [x for x in xs or [] if x and str(x).strip()]


def more_blocks():
    out = []
    td = load(p("content/more/things-to-do.json"), {}) or {}
    if td:
        blk = {"heading": td.get("heading") or "Things to do"}
        if clean(td.get("paragraphs")):
            blk["paragraphs"] = clean(td.get("paragraphs"))
        if clean(td.get("items")):
            blk["items"] = clean(td.get("items"))
        out.append(blk)
        for s in td.get("sections") or []:
            b = {"heading": s.get("heading", ""), "sub": True}
            if clean(s.get("paragraphs")):
                b["paragraphs"] = clean(s.get("paragraphs"))
            if clean(s.get("items")):
                b["items"] = clean(s.get("items"))
            out.append(b)
    for name in ("area", "events", "media"):
        f = load(p(f"content/more/{name}.json"), {}) or {}
        if not f:
            continue
        b = {"heading": f.get("heading", "")}
        if clean(f.get("paragraphs")):
            b["paragraphs"] = clean(f.get("paragraphs"))
        if clean(f.get("items")):
            b["items"] = clean(f.get("items"))
        out.append(b)
    return out


def main():
    header = load(p("content/header.json"), {}) or {}
    sections_cfg = load(p("content/sections.json"), {}) or {}
    google = (load(p("data/google.json"), {}) or {}).get("places", {})
    touched, seen = [], set()
    entries = []
    for folder in ("places", "skip", "shopping"):
        entries += build_entries(folder, google, touched, seen)

    def split(es):
        """Entries -> (listings for the place sections, shopping, skip) by their tags."""
        return ([e for e in es if any(t in PLACE_SECTIONS for t in e["sections"])],
                [e for e in es if "shopping" in e["sections"]],
                [e for e in es if "skip" in e["sections"]])

    listings, shopping, skip = split(entries)

    preview = {
        "site": {"title": "Astoria.food", "tagline": header.get("tagline") or "", "updated": TODAY},
        "sections": SECTIONS,
        "listings": listings,
        "shopping": shopping,
        "intros": {k: clean((sections_cfg.get(k) or {}).get("intro")) for k in ALL_SECTIONS + ("more",)
                   if isinstance(sections_cfg.get(k), dict) and clean((sections_cfg.get(k) or {}).get("intro"))},
        "skip": skip,
        "about": clean(header.get("about")),
        "notes": clean(header.get("notes")),
        "more": more_blocks(),
    }
    live = copy.deepcopy(preview)
    # Section switches (content/sections.json): hidden on the live site, still in the preview.
    def on(key):
        v = sections_cfg.get(key, True)
        return (v.get("publish", True) if isinstance(v, dict) else v) is not False
    live["sections"] = [s for s in live["sections"] if on(s["id"])]
    kept = []
    for e in copy.deepcopy(entries):
        e["sections"] = [t for t in e["sections"] if on(t)]
        pt = [t for t in e["sections"] if t in PLACE_SECTIONS]
        e.pop("section", None)
        if pt:
            e["section"] = pt[0]
        if e["sections"]:
            kept.append(e)
    live["listings"], live["shopping"], live["skip"] = split(kept)
    if not on("more"):
        live["more"] = []
    if not header.get("show_ratings"):
        for L in live["listings"] + live["shopping"] + live["skip"]:
            L.pop("mine", None)

    # Keep the previous "updated" date unless the content itself changed.
    def content_only(d):
        d = copy.deepcopy(d)
        d["site"].pop("updated", None)
        for L in d.get("listings", []) + d.get("shopping", []):
            L.pop("google", None)
        return d

    for name, data in (("site.json", live), ("preview.json", preview)):
        prev = load(p("data", name))
        if prev and content_only(prev) == content_only(data):
            data["site"]["updated"] = prev["site"].get("updated", TODAY)
        print(f"{'wrote' if dump(p('data', name), data) else 'unchanged'} data/{name}")
    if touched:
        print("updated content files:", ", ".join(touched))


if __name__ == "__main__":
    main()
