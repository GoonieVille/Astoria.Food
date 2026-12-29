"""Build the site's data from the Pages CMS content.

Inputs (all edited in Pages CMS)
- content/places/*.json  one file per listing (restaurant, bar, shop, place to skip…),
                         with a photo and summary of the place, a list of visits ("Meal reports"
                         in the CMS, each with its own food photos) and "sections" tags saying
                         where it shows
- content/suggest.json   the "Suggest a place" page: its wording and on/off switch (see suggest_page.py).
                         What visitors send lands in content/suggestions/, which this script never reads
- content/sections.json  the card sections, in display order: id, name, publish switch,
                         intro text, which details each section's cards show, card style
- content/more.json      not here any more: the More section moved to goonieville.com. The code still
                         shows one if the file comes back
- content/festivals.json the Festivals section: its heading, intro and on/off switch
- content/events/*.json  the festivals in it, sent by the shared database
- content/header.json    tagline, intro above the listings, About text, Goonieville band, show_ratings,
                         and the warning for visitors with JavaScript off
- data/google.json       Google ratings by listing id (kept up to date by the weekly job)

Outputs
- data/site.json     what astoria.food shows. Unpublished sections are left out, and
                     personal ratings and meal reports (text and photos) are left out unless
                     show_ratings is on.
- data/preview.json  everything, with personal ratings (trial.html / place.html?preview=1)

Housekeeping it does in content/ and .pages.yml:
- moves a review written inside a visit (the old layout) up to the listing's summary, and a
  visit's separate food/service/other boxes (also old) into its list of ratings
- stamps a "posted" date (today, Pacific time) on any new visit, and makes sure every visit has
  a date of its own: blank or "Regularly" becomes the day it was posted
- stores every date as YYYY-MM-DD (YYYY-MM if only the month is known), however it was typed
- puts today's date on a new listing if its date was left blank, and swaps a listing's "Regularly"
  for its latest visit's date once it has one
- fills the read-only Section(s) / Last visited / Last updated columns and a missing address (from Google)
- gives a new section an id, and keeps the Sections picker in .pages.yml in step with the
  section names and order in content/sections.json

Visits are ordered by meal date, latest first (by the day posted if there's no usable date).
Last visited is the latest visit's date, or the date on the listing if there are no visits.
The rating on the card is from the latest visit that has any stars.
Overall rating: food 40%, service 40%, other 20%, re-weighted over the rated categories.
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


def stored_date(v):
    """Editor's date text -> the one form dates are stored in: YYYY-MM-DD, YYYY-MM or Regularly.

    Takes 1/2/2026, 1/2/26, 2026-1-2, Jan 2, 2026 and Jan, 2026. Anything else, including a day
    that doesn't exist (2/29/2025), is returned as typed.
    """
    v = (v or "").strip()
    if re.fullmatch(r"regularly!?", v, re.I):
        return "Regularly"
    year = month = day = None
    if m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})", v):
        month, day, year = int(m[1]), int(m[2]), int(m[3])
    elif m := re.fullmatch(r"(\d{4})[/.-](\d{1,2})(?:[/.-](\d{1,2}))?", v):
        year, month, day = int(m[1]), int(m[2]), int(m[3]) if m[3] else None
    elif m := re.fullmatch(r"([A-Za-z]{3})[a-z]*\.?(?:\s+(\d{1,2})(?:st|nd|rd|th)?)?,?\s+(\d{4})", v):
        if m[1].lower() in MONTHS:
            year, month, day = int(m[3]), MONTHS.index(m[1].lower()) + 1, int(m[2]) if m[2] else None
    if year is None:
        return v or None
    if year < 100:
        year += 2000
    try:
        full = datetime.date(year, month, 1 if day is None else day).isoformat()
    except ValueError:
        return v
    return full if day is not None else full[:7]


def date_visit(v):
    """Give a posted visit a real date, as the CMS date picker saves it (YYYY-MM-DD).

    "Regularly" is only for listings; that or a blank becomes the day the visit was posted.
    """
    date = stored_date(v.get("visited"))
    if date in (None, "Regularly"):
        date = v["posted"]
    if v.get("visited") == date:
        return False
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", date):
        return False   # not a full date: leave what was typed
    v["visited"] = date
    return True


def experience_heading(date):
    """Heading for the meal review, from a stored_date(). Never says more than the date does."""
    date = date or ""
    m = re.fullmatch(r"\d\d(\d\d)-(\d\d)-(\d\d)", date)
    if m:
        return f"My experience on {m[2]}/{m[3]}/{m[1]}"
    m = re.fullmatch(r"(\d{4})-(\d\d)", date)
    if m:
        return f"My experience in {datetime.date(int(m[1]), int(m[2]), 1):%B %Y}"
    return "My experience"


def num(x):
    try:
        n = float(x)
        return n if 1 <= n <= 5 else None
    except (TypeError, ValueError):
        return None


def list_ratings(v):
    """Old layout: food, service and other were separate boxes. Turn them into the visit's list of ratings."""
    old = [k + s for k in WEIGHTS for s in ("", "_note")] + ["other_label"]
    if v.get("ratings") or not any(str(v.get(k) or "").strip() for k in old):
        return False
    v["ratings"] = []
    for k in WEIGHTS:
        score, note = v.get(k), v.get(f"{k}_note")
        if score or note:
            entry = {"what": k, "stars": score, "note": note}
            if k == "other":
                entry["label"] = v.get("other_label")
            v["ratings"].append({a: b for a, b in entry.items() if b})
    for k in old:
        v.pop(k, None)
    return True


def mine(v):
    """A visit's ratings and notes; the first entry counts if a kind of rating is entered twice.

    Stars are optional: a note without them shows, but only starred entries make up "overall".
    """
    seen, rated, out = set(), {}, {}
    for x in v.get("ratings") or []:
        k, score, note = x.get("what"), num(x.get("stars")), (x.get("note") or "").strip()
        if k not in WEIGHTS or k in seen or (score is None and not note):
            continue
        seen.add(k)
        if score is not None:
            rated[k] = out[k] = score
        if note:
            out[f"{k}Note"] = note
        if k == "other":
            out["otherLabel"] = (x.get("label") or "").strip() or "Other"
    if rated:
        total = sum(WEIGHTS[k] for k in rated)
        out["overall"] = round(sum(s * WEIGHTS[k] for k, s in rated.items()) / total, 1)
    return out or None


def meal_order(v):
    """Sort key: the date of the meal, or the day it was posted if that isn't a full or month date."""
    posted = v.get("posted") or ""
    date = stored_date(v.get("visited")) or ""
    return (date if re.match(r"\d{4}-\d\d", date) else posted, posted)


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


def visit_photos(v):
    photos = v.get("photos") or []
    if isinstance(photos, str):
        photos = [photos]
    return [x.strip() for x in photos if x and x.strip()]


def split_summary(place):
    """Old layout: the summary of the place was the "review" of its newest visit. Move it to the listing."""
    visits = place.get("visits") or []
    if (place.get("summary") or "").strip():
        return False
    written = [v for v in visits if (v.get("review") or "").strip()]
    if not written:
        return False
    v = max(written, key=lambda x: x.get("posted") or "")
    place["summary"] = v.pop("review")
    if not (place.get("visited") or "").strip() and (v.get("visited") or "").strip():
        place["visited"] = v["visited"]
    place["last_updated"] = v.get("posted") or place.get("last_updated") or ""
    if not any(str(x or "").strip() for k, x in v.items() if k not in ("posted", "visited")):
        visits.remove(v)   # it held only the summary, so there is no meal report to keep
    return True


SHOW_KEYS = ("status", "last_visited", "my_rating", "google", "directions", "travelocity", "count")


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower().replace("'", "")).strip("-") or "section"


def load_sections():
    """content/sections.json -> ordered list; gives new sections a stable id (saved back)."""
    path = p("content/sections.json")
    cfg = load(path, {}) or {}
    secs = cfg.get("sections") or []
    used, changed = {"festivals"}, False   # that id belongs to the Festivals section
    for sec in secs:
        sid = (sec.get("id") or "").strip()
        if not sid or sid in used:
            base = slugify(sec.get("name")); sid = base; n = 2
            while sid in used:
                sid = f"{base}-{n}"; n += 1
            sec["id"] = sid
            changed = True
        used.add(sid)
    if changed:
        dump(path, cfg)
    return secs


def sync_pages_yml(secs):
    """Keep the Sections picker's choices (labels and order) matching content/sections.json."""
    import yaml
    path = p(".pages.yml")
    text = open(path).read()
    head, _, body = text.partition("\n\n")
    cfg = yaml.safe_load(text)
    values = [{"label": s.get("name") or s["id"], "value": s["id"]} for s in secs]
    hit = False
    for entry in cfg.get("content", []):
        for f in entry.get("fields", []) if entry.get("type") == "collection" else []:
            if f.get("name") == "sections" and f.get("type") == "select":
                hit = True
                if f.setdefault("options", {}).get("values") != values:
                    f["options"]["values"] = values
                    with open(path, "w") as out:
                        out.write(head + "\n\n" + yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=120))
                    return True
    return False


def build_entries(google, touched, valid_ids, first_id):
    out = []
    secs = (load(p("content", "sections.json"), {}) or {}).get("sections") or []
    sec_names = {x["id"]: (x.get("name") or x["id"]) for x in secs if x.get("id")}
    sec_pos = {x["id"]: i for i, x in enumerate(secs) if x.get("id")}
    for path in sorted(glob.glob(p("content", "places", "*.json"))):
        pid = os.path.splitext(os.path.basename(path))[0]
        place = load(path)
        tags = place.get("sections")
        if isinstance(tags, str):
            tags = [tags]
        tags = [t for t in (tags or []) if t in valid_ids]
        dirty = split_summary(place)
        for v in place.get("visits") or []:
            dirty = list_ratings(v) or dirty
        # Stamp new visits with the date they were posted, and see that each has a meal date.
        for v in place.get("visits") or []:
            if has_content(v):
                if not (v.get("posted") or "").strip():
                    v["posted"] = TODAY
                    dirty = True
                dirty = date_visit(v) or dirty
        # Fill in a missing address from Google (once; edit it in the CMS if it's wrong).
        if place.get("skip_google"):
            google = {k: v for k, v in google.items() if k != pid}
        gaddr = ((google.get(pid) or {}).get("address") or "").strip()
        if gaddr and not (place.get("address") or "").strip():
            place["address"] = re.sub(r",\s*Astoria(, OR)?$", "", gaddr)
            dirty = True
        visits = [v for v in (place.get("visits") or []) if has_content(v)]
        # Latest meal first; for the same day, the one added later.
        visits = sorted(reversed(visits), key=meal_order, reverse=True)
        summary = (place.get("summary") or "").strip()
        if summary and not visits and not (place.get("last_updated") or "") and not (place.get("visited") or "").strip():
            place["visited"] = TODAY   # a new listing
            dirty = True
        typed = place.get("visited")
        if typed and stored_date(typed) != typed:
            place["visited"] = stored_date(typed)
            dirty = True
        visited = visits[0]["visited"] if visits else place.get("visited")
        if visits and stored_date(place.get("visited")) == "Regularly":
            place["visited"] = visited
            dirty = True
        posted = max([v.get("posted") or "" for v in visits] + [place.get("last_updated") or ""])
        if summary and not posted:
            posted = TODAY
        cols = {
            "section_list": ", ".join(sec_names[t] for t in sorted(tags, key=sec_pos.get)),
            "last_visited": stored_date(visited) or "",
            "last_updated": posted,
        }
        if any(place.get(k, "") != val for k, val in cols.items()):
            place.update(cols)
            dirty = True
        if dirty and dump(path, place):
            touched.append(pid)
        L = {"id": pid, "name": place.get("name") or pid, "sections": tags}
        if place.get("kind"):
            L["kind"] = place["kind"]
        lv = stored_date(visited)
        if summary or visits:
            L["review"] = summary
            L["status"] = "reviewed" if lv else "initial"
            if lv:
                L["lastVisited"] = lv
            if posted:
                L["posted"] = posted
        else:
            L["status"] = "unreviewed"
        reports = []
        for v in visits:
            m, photos = mine(v), [web_photo(x) for x in visit_photos(v)]
            if m or photos:
                report = {"heading": experience_heading(stored_date(v.get("visited")))}
                if m:
                    report["mine"] = m
                    if "overall" in m:
                        L.setdefault("mine", m)
                if photos:
                    report["photos"] = photos
                reports.append(report)
        if reports:
            L["reports"] = reports
        for k in ("website", "address", "photo_alt"):
            if (place.get(k) or "").strip():
                L[k] = place[k].strip()
        if (place.get("photo") or "").strip():
            L["photo"] = web_photo(place["photo"].strip())
        for k in ("featured", "recommended"):   # sorts to the top / gets the gold tag
            if place.get(k):
                L[k] = True
        if google.get(pid):
            L["google"] = google[pid]
        out.append(L)
    return out


def clean(xs):
    return [x for x in xs or [] if x and str(x).strip()]


def block(b):
    out = {"heading": (b.get("heading") or "").strip()}
    for k in ("paragraphs", "items"):
        if clean(b.get(k)):
            out[k] = clean(b.get(k))
    return out


def build_festivals():
    """The Festivals section, or None while it's switched off or empty.

    Its heading and intro are in content/festivals.json. The festivals are the events switched on for Astoria.food in
    the shared database, which sends them to content/events/ (don't edit them here).
    """
    cfg = load(p("content/festivals.json"), {}) or {}
    items, used = [], set()
    for path in sorted(glob.glob(p("content", "events", "*.json"))):
        e = load(path)
        name = str(e.get("name") or "").strip()
        start, end = (stored_date(str(e.get(k) or "")) or "" for k in ("start", "end"))
        if not name or not re.fullmatch(r"\d{4}-\d\d-\d\d", start):
            continue
        fid = base = slugify(name)
        n = 2
        while fid in used:
            fid, n = f"{base}-{n}", n + 1
        used.add(fid)
        item = {"id": fid, "name": name, "start": start}
        if re.fullmatch(r"\d{4}-\d\d-\d\d", end) and end > start:
            item["end"] = end
        for k, source in (("kind", "about"), ("hours", "time"), ("tickets", "tickets"), ("usually", "usually"), ("venue", "venue"),
                          ("address", "address"), ("website", "link"), ("description", "description")):
            if str(e.get(source) or "").strip():
                item[k] = str(e[source]).strip()
        town = str(e.get("town") or "").strip()
        if town and town != "Astoria":
            item["address"] = ", ".join(x for x in (item.get("address"), town) if x)
        items.append(item)
    if cfg.get("show") is False or not items:
        return None
    return {"heading": str(cfg.get("heading") or "").strip() or "Festivals", "intro": clean(cfg.get("intro")), "items": items}


def main():
    header = load(p("content/header.json"), {}) or {}
    google = (load(p("data/google.json"), {}) or {}).get("places", {})
    secs = load_sections()
    yml_changed = sync_pages_yml(secs)
    ids = [s["id"] for s in secs]
    touched = []
    entries = build_entries(google, touched, set(ids), ids[0] if ids else "")

    sections = []
    for s in secs:
        out = {"id": s["id"], "name": (s.get("name") or s["id"]).strip(), "publish": s.get("publish", True) is not False,
               "show": {k: bool(s.get("show_" + k)) for k in SHOW_KEYS}}
        if clean(s.get("intro")):
            out["intro"] = clean(s.get("intro"))
        if s.get("warning_style"):
            out["style"] = "warning"
        sections.append(out)

    more_cfg = load(p("content/more.json"), {}) or {}
    pages = []
    for pg in more_cfg.get("pages") or []:
        b = block(pg)
        b["publish"] = pg.get("publish", True) is not False
        subs = [block(x) for x in pg.get("sub_sections") or []]
        if subs:
            b["sub"] = subs
        pages.append(b)
    more = {"heading": (more_cfg.get("heading") or "More").strip(), "publish": more_cfg.get("publish", True) is not False,
            "intro": clean(more_cfg.get("intro")), "pages": pages}

    preview = {
        "site": {"title": "Astoria.food", "tagline": header.get("tagline") or "", "updated": TODAY},
        "sections": sections,
        "entries": entries,
        "faq": [{"q": (f.get("question") or "").strip(), "a": clean(f.get("answer"))}
                for f in header.get("faq") or [] if (f.get("question") or "").strip()],
        "notes": clean(header.get("notes")),
        "more": more,
    }
    band = {k: str(v or "").strip() for k, v in (header.get("goonieville") or {}).items()}
    if band.get("heading"):
        preview["goonieville"] = band
    festivals = build_festivals()
    if festivals:
        preview["festivals"] = festivals

    live = copy.deepcopy(preview)
    live["sections"] = [s for s in live["sections"] if s["publish"]]
    on = {s["id"] for s in live["sections"]}
    kept = []
    for e in live["entries"]:
        e["sections"] = [t for t in e["sections"] if t in on]
        if e["sections"]:
            kept.append(e)
    live["entries"] = kept
    live["more"]["pages"] = [pg for pg in live["more"]["pages"] if pg["publish"]]
    if not live["more"]["publish"]:
        live["more"]["pages"] = []
    if not header.get("show_ratings"):
        for e in live["entries"]:
            for k in ("mine", "reports"):
                e.pop(k, None)
        for s in live["sections"]:
            s["show"]["my_rating"] = False

    import seo
    pages = seo.page_slugs(live)
    for e in live["entries"]:
        if e["id"] in pages:
            e["page"] = pages[e["id"]]

    def content_only(d):
        d = copy.deepcopy(d)
        d["site"].pop("updated", None)
        for e in d.get("entries", []):
            e.pop("google", None)
        return d

    for name, data in (("site.json", live), ("preview.json", preview)):
        prev = load(p("data", name))
        if prev and "entries" in prev and content_only(prev) == content_only(data):
            data["site"]["updated"] = prev["site"].get("updated", TODAY)
        print(f"{'wrote' if dump(p('data', name), data) else 'unchanged'} data/{name}")
    seo_changed = seo.build(live, str(header.get("js_warning") or "").strip())
    if seo_changed:
        print("search-engine files:", ", ".join(seo_changed[:8]) + (f" and {len(seo_changed)-8} more" if len(seo_changed) > 8 else ""))
    if touched:
        print("updated listing files:", ", ".join(touched))
    if yml_changed:
        print("updated the Sections picker in .pages.yml")


if __name__ == "__main__":
    main()
