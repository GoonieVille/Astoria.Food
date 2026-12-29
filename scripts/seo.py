"""Search-engine helpers for astoria.food, run at the end of build_site.py.

- Pre-renders the home page: writes the same markup the page script draws (intro, menu, cards,
  More, FAQ, dates) into index.html between <!--pre:NAME--> markers, so search engines and link
  previews see the reviews without running JavaScript. The page script redraws the same content
  when it runs, so visitors see no difference.
- Writes a static page for each reviewed listing at places/<id>/index.html (not for Things to skip).
- Writes trial.html, David's preview page, as a copy of index.html that reads data/preview.json.
  Change index.html, never trial.html.
- Writes the "Suggest a place" page (see suggest_page.py).
- Writes sitemap.xml and robots.txt.

Only live data (data/site.json) is used, so unpublished sections and hidden ratings stay hidden.
"""
import datetime
import json
import os
import re
import shutil
from urllib.parse import quote
from zoneinfo import ZoneInfo

import suggest_page

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://astoria.food"
GOONIEVILLE = "https://goonieville.com"
OG_IMAGE = SITE + "/images/og.png"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
LONG_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]
SCHEMA_TYPE = {"food": "Restaurant", "coffee": "CafeOrCoffeeShop", "beer": "BarOrPub", "wine": "BarOrPub",
               "cocktails": "BarOrPub"}


def p(*parts):
    return os.path.join(ROOT, *parts)


# ---------- the same helpers the page script uses ----------
def esc(s):
    s = "" if s is None else str(s)
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;").replace("'", "&#39;"))


def md(t):
    s = esc(t)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noopener">\1</a>', s)
    return re.sub(r"\*([^*]+)\*", r"<em>\1</em>", s)


def paras(lst):
    return "".join(f"<p>{md(x)}</p>" for x in lst or [])


def intro(lst):
    return f'<div class="intro2">{paras(lst)}</div>' if lst else ""


def fmt_date(d):
    if not d:
        return ""
    y, m, day = (int(x) for x in d.split("-"))
    return f"{LONG_MONTHS[m - 1]} {day}, {y}"


def fmt_month(d):
    y, m = (int(x) for x in d.split("-")[:2])
    return f"{MONTHS[m - 1]}, {y}"


def stars(r):
    n = int(r + 0.5)
    return "★" * n + "☆" * (5 - n)


def pstars(r):
    import math
    w = math.floor(r * 2 + 0.5) / 2 / 5 * 100
    w = int(w) if w == int(w) else w
    return f'<span class="pstars" aria-hidden="true"><span style="width:{w}%">★★★★★</span></span>'


def js_num(x):
    return f"{x:.1f}"


def street_no(a):
    m = re.search(r"\b\d+[A-Za-z]?\b", str(a or ""))
    return m.group(0) if m else ""


def pin_ok(l, g):
    return not l.get("address") or not g.get("address") or street_no(l["address"]) == street_no(g["address"])


def q(l):
    return quote(f"{l['name']} Astoria OR", safe="~()*!.'")


def enc(s):
    return quote(s, safe="~()*!.'")


def directions_url(l):
    g = l.get("google") or {}
    url = "https://www.google.com/maps/dir/?api=1&destination=" + enc(l["name"] + (", " + l["address"] if l.get("address") else "") + ", Astoria, OR")
    if g.get("placeId") and pin_ok(l, g):
        url += "&destination_place_id=" + g["placeId"]
    return url


def rating_link(src, label, obj, l):
    obj = obj or {}
    url = obj.get("url")
    if not url:
        if src == "google":
            url = (f"https://www.google.com/maps/place/?q=place_id:{obj['placeId']}" if obj.get("placeId")
                   else f"https://www.google.com/maps/search/?api=1&query={q(l)}")
        else:
            url = f"https://www.travelocity.com/Hotel-Search?destination={q(l)}"
    if obj.get("rating") is not None:
        inner = (f'<span class="stars" aria-hidden="true">{stars(obj["rating"])}</span><span>{js_num(obj["rating"])}</span>'
                 + (f'<span class="na">({obj["count"]:,})</span>' if obj.get("count") else ""))
        title = f"{label}: {obj['rating']:g} out of 5" + (f" as of {obj['asOf']}" if obj.get("asOf") else "")
    else:
        inner = '<span class="na">see rating</span>'
        title = f"View {l['name']} on {label}"
    return f'<a class="rating" href="{esc(url)}" target="_blank" rel="noopener" title="{esc(title)}"><span class="src">{label}</span>{inner}</a>'


def directions(l):
    return (f'<a class="maplink" href="{esc(directions_url(l))}" target="_blank" rel="noopener" title="Directions to {esc(l["name"])}">'
            '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2a7 7 0 0 0-7 7c0 5.2 7 13 7 13s7-7.8 7-13a7 7 0 0 0-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5z"/></svg>Directions</a>')


def visited_text(l, updated):
    v = l.get("lastVisited")
    if not v:
        return "Last visited: <b>not yet</b>" if l.get("status") == "unreviewed" else "Last visited: <b>date not logged yet</b>"
    if re.match(r"^\d{4}-\d\d(-\d\d)?$", v):
        return f"Last visited: <b>{fmt_month(v)}</b>"
    m = re.match(r"^(\d{1,2})/\d{1,2}/(\d{4})$", v)
    if m:
        return f"Last visited: <b>{fmt_month(m.group(2) + '-' + m.group(1))}</b>"
    if v.lower() == "regularly":
        return f"Last visited: <b>Regularly</b> (as of last site update in {fmt_month(updated)})"
    return f"Last visited: <b>{esc(v)}</b>"


def card(l, sec, updated):
    show = sec.get("show") or {}
    reviewed = l.get("status") != "unreviewed"
    badge = ("" if not show.get("status") else
             '<span class="badge b-reviewed">Reviewed</span>' if l.get("status") == "reviewed" else
             '<span class="badge b-initial">First impressions</span>' if l.get("status") == "initial" else
             '<span class="badge b-unreviewed">Not yet reviewed</span>')
    pick = '<span class="badge b-recommended">Recommended</span>' if l.get("recommended") and sec.get("style") != "warning" else ""
    badges = f'<span class="badges">{badge}{pick}</span>' if badge or pick else ""
    name = (f'<a href="{esc(l["website"])}" target="_blank" rel="noopener">{esc(l["name"])}</a>' if l.get("website") else esc(l["name"]))
    if l.get("review"):
        body = f'<p class="review clamp">{md(l["review"])}</p><button class="toggle" hidden>Read more</button>'
    elif show.get("status") and not reviewed:
        body = ("<p class=\"note\">I haven't reviewed this one yet. It's on my list — check back soon."
                + (f" ({esc(l['address'])})" if l.get("address") else "") + "</p>")
    else:
        body = ""
    chips = []
    if show.get("last_visited"):
        chips.append(f'<span class="visited">{visited_text(l, updated)}</span>')
    if show.get("my_rating") and l.get("mine"):
        o = l["mine"]["overall"]
        href = f"/places/{l['page']}/" if l.get("page") else f"place.html?id={quote(l['id'])}"
        chips.append(f'<a class="mine" href="{href}" title="My rating: {o:g} out of 5. Read my latest review"><span class="src">My rating</span>{pstars(o)}<span>{js_num(o)}</span></a>')
    if show.get("directions"):
        chips.append(directions(l))
    if show.get("google"):
        chips.append(rating_link("google", "Google", l.get("google"), l))
    if show.get("travelocity"):
        chips.append(rating_link("travelocity", "Travelocity", l.get("travelocity"), l))
    cls = " ".join(x for x in ["card", "unreviewed" if show.get("status") and not reviewed else "",
                               "warn" if sec.get("style") == "warning" else ""] if x)
    meta = f'<div class="meta">{"".join(chips)}</div>' if chips else ""
    return (f'<article class="{cls}" data-id="{esc(l["id"])}" data-name="{esc(l["name"])}"><div><div class="kind">{esc(l.get("kind") or "")}</div>'
            f'<h3>{name}{badges}</h3></div>{body}{meta}</article>')


def slug_more(s):
    return "more-" + re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", str(s).lower()))


def long_day(d, year=True):
    x = datetime.date.fromisoformat(d)
    return f"{x:%A}, {LONG_MONTHS[x.month - 1]} {x.day}" + (f", {x.year}" if year else "")


def festival_card(f, today):
    """Keep in step with festivalCard() in index.html, which redraws this with the visitor's date."""
    start, end = f.get("start"), f.get("end") or f.get("start")
    if start and end >= today:
        when = (f"<b>{long_day(start)}</b>" if end == start else
                f"<b>{long_day(start, start[:4] != end[:4])} to {long_day(end)}</b>")
        if f.get("hours"):
            when += f'<br>{esc(f["hours"])}'
        if f.get("tickets"):
            when += f'<br>Tickets: {esc(f["tickets"])}'
    else:
        when = "<b>Next date not announced yet</b>" + (f'<br>Usually held: {esc(f["usually"])}' if f.get("usually") else "")
    name = (f'<a href="{esc(f["website"])}" target="_blank" rel="noopener">{esc(f["name"])}</a>' if f.get("website") else esc(f["name"]))
    place = ", ".join(x for x in (f.get("venue"), f.get("address")) if x)
    body = f'<p class="review clamp">{md(f["description"])}</p><button class="toggle" hidden>Read more</button>' if f.get("description") else ""
    meta = (f'<div class="meta"><span class="visited">{esc(place)}</span>{directions({"name": f.get("venue") or f["name"], "address": f.get("address")})}</div>'
            if place else "")
    return (f'<article class="card" data-id="{esc(f["id"])}" data-name="{esc(f["name"])}"><div><div class="kind">{esc(f.get("kind") or "")}</div>'
            f'<h3>{name}</h3></div><p class="when">{when}</p>{body}{meta}</article>')


def current_festivals(data):
    """(festivals to show, today). One that's over stays only if it's yearly, which "usually held" says."""
    today = datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    items = (data.get("festivals") or {}).get("items") or []
    ahead = [f for f in items if (f.get("end") or f["start"]) >= today]
    return sorted(ahead, key=lambda f: f["start"]) + [f for f in items if f not in ahead and f.get("usually")], today


def render_festivals(data):
    fest = data.get("festivals")
    items, today = current_festivals(data)
    n = len(items)
    if not n:
        return ""
    return (f'<section class="cat" id="festivals"><h2>{esc(fest["heading"])} <small>{n} festival{"s" if n > 1 else ""}</small></h2>'
            f'{intro(fest.get("intro"))}<div class="grid">{"".join(festival_card(f, today) for f in items)}</div></section>')


def festivals_at(data):
    """Where Festivals goes among the sections: above the first "things to skip" one, or last."""
    return next((i for i, s in enumerate(data["sections"]) if s.get("style") == "warning"), len(data["sections"]))


def render_main(data):
    out = []
    at = festivals_at(data)
    for i, s in enumerate(data["sections"]):
        if i == at:
            out.append(render_festivals(data))
        items = [l for l in data["entries"] if s["id"] in (l.get("sections") or [])]
        items.sort(key=lambda a: (a.get("status") == "unreviewed", not a.get("featured"), a["name"].lower()))
        if not items:
            continue
        count = (f" <small>{len(items)} place{'s' if len(items) > 1 else ''}</small>" if (s.get("show") or {}).get("count") else "")
        out.append(f'<section class="cat" id="{esc(s["id"])}"><h2>{esc(s["name"])}{count}</h2>{intro(s.get("intro"))}'
                   f'<div class="grid">{"".join(card(l, s, data["site"]["updated"]) for l in items)}</div></section>')
    if at == len(data["sections"]):
        out.append(render_festivals(data))
    return "".join(out)


def items_list(xs):
    return f'<ul>{"".join(f"<li>{md(i)}</li>" for i in xs)}</ul>' if xs else ""


def render_more(data):
    more = data.get("more") or {}
    pages = more.get("pages") or []
    if not pages:
        return ""
    h = f'<h2>{esc(more.get("heading") or "More")}</h2>' + intro(more.get("intro"))
    for b in pages:
        h += f'<h3 id="{slug_more(b["heading"])}">{esc(b["heading"])}</h3>' + paras(b.get("paragraphs")) + items_list(b.get("items"))
        for x in b.get("sub") or []:
            h += f'<h4 id="{slug_more(x["heading"])}">{esc(x["heading"])}</h4>' + paras(x.get("paragraphs")) + items_list(x.get("items"))
    return h


def render_goonieville(data):
    """The band that links to goonieville.com. Keep in step with the page script in index.html."""
    g = data.get("goonieville")
    if not g:
        return ""
    return (f'<div><h2>{esc(g["heading"])}</h2><p>{md(g.get("text"))}</p></div>'
            f'<a class="button" href="{GOONIEVILLE}/">{esc(g.get("button") or "Go to Goonieville")}</a>')


def render_faq(data):
    faq = data.get("faq") or []
    if not faq:
        return ""
    return ('<ul class="faq">' + "".join(
        f'<li><button type="button" aria-expanded="false" aria-controls="faq{i}"><span class="sign" aria-hidden="true">+</span>'
        f'<span>{md(f["q"])}</span></button><div class="ans" id="faq{i}" hidden>{paras(f["a"])}</div></li>'
        for i, f in enumerate(faq)) + "</ul>")


def render_nav(data):
    has = lambda s: any(s["id"] in (l.get("sections") or []) for l in data["entries"])
    at = festivals_at(data)
    targets = [(s["id"], s["name"]) for s in data["sections"][:at] if has(s)]
    if current_festivals(data)[0]:
        targets.append(("festivals", data["festivals"]["heading"]))
    targets += [(s["id"], s["name"]) for s in data["sections"][at:] if has(s)]
    if (data.get("more") or {}).get("pages"):
        targets.append(("more", data["more"].get("heading") or "More"))
    if data.get("faq"):
        targets.append(("about", "About"))
    return "".join(f'<a href="#{esc(i)}">{esc(n)}</a>' for i, n in targets)


def fill(html, name, inner):
    pat = re.compile(r"(<!--pre:%s-->).*?(<!--/pre:%s-->)" % (name, name), re.S)
    if not pat.search(html):
        raise SystemExit(f"index.html is missing the <!--pre:{name}--> marker")
    return pat.sub(lambda m: m.group(1) + inner + m.group(2), html)


def render_jsoff(text):
    """The warning inside <noscript>, which browsers show only when JavaScript is off."""
    return f'<p class="jsoff"><span data-nosnippet>{md(text)}</span></p>' if text else ""


def prerender_home(data, js_warning):
    path = p("index.html")
    html = open(path, encoding="utf-8").read()
    new = html
    for name, inner in [("jsoff", render_jsoff(js_warning)),
                        ("tagline", esc(data["site"].get("tagline") or "")),
                        ("updatedTop", "Last updated " + fmt_date(data["site"]["updated"])),
                        ("nav", render_nav(data)),
                        ("notes", paras(data.get("notes"))),
                        ("main", render_main(data)),
                        ("suggest", suggest_page.home_line(suggest_page.load())),
                        ("goonieville", render_goonieville(data)),
                        ("more", render_more(data)),
                        ("faq", render_faq(data)),
                        ("updated", fmt_date(data["site"]["updated"]))]:
        new = fill(new, name, inner)
    if new != html:
        open(path, "w", encoding="utf-8").write(new)
        return True
    return False


# ---------- one static page per reviewed listing ----------
def preview_page():
    """trial.html: the home page without its pre-rendered text, search-engine tags or visit counts."""
    html = open(p("index.html"), encoding="utf-8").read()
    blank = {"main": '<p class="empty">Loading…</p>',
             "jsoff": render_jsoff("JavaScript is off in your browser, and this preview needs it. Turn it on and reload the page.")}
    html = re.sub(r"<!--pre:(\w+)-->.*?<!--/pre:\1-->",
                  lambda m: blank.get(m[1], ""), html, flags=re.S)
    for pattern, new in (
        (r"<title>.*?</title>", '<title>Astoria.food (preview with my ratings)</title>\n<meta name="robots" content="noindex">'),
        (r'<link rel="canonical".*?<script type="application/ld\+json">.*?</script>\n', ""),
        (r"<!-- GoatCounter:.*?</script>\n", ""),
        (r"</style>", "  .trialbar{background:var(--buoy);color:#13262b;padding:8px 20px;font-size:.9rem;text-align:center}\n"
                      "  .trialbar a{font-weight:600}\n</style>"),
        (r"<body>\n", '<body>\n<div class="trialbar">Preview: shows your ratings and every section, published or not. '
                      'The live site is <a href="/">astoria.food</a>.</div>\n'),
        (r"const PREVIEW = false;", "const PREVIEW = true;"),
        (r"data/site\.json", "data/preview.json"),
    ):
        html, n = re.subn(pattern, lambda m: new, html, flags=re.S)
        if n != 1:
            raise SystemExit(f"index.html: expected one match for {pattern} when making trial.html, found {n}")
    return html


def page_listings(data):
    warn = {s["id"] for s in data["sections"] if s.get("style") == "warning"}
    return [l for l in data["entries"] if l.get("review") and not (set(l.get("sections") or []) & warn)]


def name_slug(name):
    s = re.sub(r"['’]", "", str(name).lower().replace("&", "and"))
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return re.sub(r"^the-", "", s) or "place"


def page_slugs(data):
    """listing id -> the address of its page (places/<slug>/), based on the listing's current name."""
    out, used = {}, set()
    for l in sorted(page_listings(data), key=lambda x: x["id"]):
        s = base = name_slug(l["name"])
        n = 2
        while s in used:
            s, n = f"{base}-{n}", n + 1
        used.add(s)
        out[l["id"]] = s
    return out


def short(text, n=155):
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text or "").replace("*", "")
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


def visited_label(v):
    if not v:
        return ""
    m = re.match(r"^(\d{4})-(\d{2})(?:-(\d{2}))?$", v)
    if m:
        return f"{MONTHS[int(m.group(2)) - 1]}, {m.group(1)}"
    m = re.match(r"^(\d{1,2})/\d{1,2}/(\d{4})$", v)
    if m:
        return f"{MONTHS[int(m.group(1)) - 1]}, {m.group(2)}"
    return "Regularly" if v.lower() == "regularly" else v


def it(s):
    return re.sub(r"\n+", "<br>", re.sub(r"\*([^*]+)\*", r"<em>\1</em>", esc(s)))


def report_photos(l, report):
    photos = report.get("photos") or []
    if not photos:
        return ""
    return '<div class="report-photos">' + "".join(
        f'<a href="{esc(src)}" target="_blank" rel="noopener"><img src="{esc(src)}" loading="lazy" '
        f'alt="{esc(l["name"].strip())}, {esc(report["heading"])}: photo {i} of {len(photos)}"></a>'
        for i, src in enumerate(photos, 1)) + "</div>"


WEIGHTS = {"food": .4, "service": .4, "other": .2}


def rating_parts(m):
    """[(kind, its name, its share of the overall rating, or "" without stars)] for what was reviewed."""
    kinds = [k for k in WEIGHTS if m.get(k) is not None or m.get(k + "Note")]
    total = sum(WEIGHTS[k] for k in kinds if m.get(k) is not None)
    names = {"food": "Food", "service": "Service", "other": m.get("otherLabel") or "Other"}
    return [(k, names[k], f"{round(WEIGHTS[k] / total * 100)}%" if m.get(k) is not None else "") for k in kinds]


def render_report(l, report, sets_overall):
    """sets_overall: this is the report the overall rating at the top of the page comes from."""
    m = report.get("mine") or {}
    blocks = {k: f'<div class="cat"><h2><span>{esc(name)}'
                 + (f' <span class="weight">(Counts {pct} toward My Overall Rating above)</span>' if pct and sets_overall else "")
                 + "</span>" + (pstars(m[k]) if pct else "") + "</h2>"
                 + (f"<p>{it(m[k + 'Note'])}</p>" if m.get(k + "Note") else "") + "</div>"
              for k, name, pct in rating_parts(m)}
    inner = blocks.pop("food", "") + report_photos(l, report) + "".join(blocks.values())   # photos go right below Food
    return f'<section class="review"><h2>{esc(report["heading"])}</h2><div class="cats">{inner}</div></section>'


def place_css():
    html = open(p("place.html"), encoding="utf-8").read()
    return re.search(r"<style>(.*?)</style>", html, re.S).group(1)


def fold_script():
    """The script that folds a long summary to three lines, shared with place.html."""
    html = open(p("place.html"), encoding="utf-8").read()
    return re.search(r'<script id="fold">.*?</script>', html, re.S).group(0)


def schema(l, sec_id, url):
    t = SCHEMA_TYPE.get(sec_id)
    if not t:
        return ""
    kind = (l.get("kind") or "").lower()
    if t == "Restaurant" and ("truck" in kind or "cart" in kind):
        t = "FoodEstablishment"
    if sec_id == "beer" and "brew" in kind:
        t = "Brewery"
    d = {"@context": "https://schema.org", "@type": t, "name": l["name"], "url": l.get("website") or url,
         "description": short(l.get("review"), 300)}
    if l.get("address"):
        street, town = l["address"], "Astoria"
        m = re.match(r"^(.*),\s*(Warrenton|Seaside|Gearhart|Cannon Beach|Long Beach|Ilwaco|Hammond)$", street)
        if m:
            street, town = m.group(1), m.group(2)
        d["address"] = {"@type": "PostalAddress", "streetAddress": street, "addressLocality": town,
                        "addressRegion": "OR", "addressCountry": "US"}
    if l.get("photo"):
        d["image"] = SITE + l["photo"]
    if l.get("google") and l["google"].get("url"):
        d["hasMap"] = l["google"]["url"]
    return '<script type="application/ld+json">' + json.dumps(d, ensure_ascii=False).replace("</", "<\\/") + "</script>"


GOAT = '<script data-goatcounter="https://astoriafood.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>'
FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
         '<link href="https://fonts.googleapis.com/css2?family=Barlow+Semi+Condensed:wght@700&family=Work+Sans:wght@400;500;600&display=swap" rel="stylesheet">')


def place_page(l, data, css, fold):
    secs = {s["id"]: s for s in data["sections"]}
    first = next((t for t in l.get("sections") or [] if t in secs), "")
    section = secs.get(first, {}).get("name", "")
    url = f"{SITE}/places/{l['page']}/"
    kind_line = " · ".join(x for x in [l.get("kind"), section] if x)
    title = f"{l['name']} — {l.get('kind') or section or 'Astoria'} in {'Warrenton' if 'Warrenton' in (l.get('address') or '') else 'Astoria'}, Oregon | Astoria.food"
    desc = short(f"{l['name']}: {l['review']}")
    image = SITE + l["photo"] if l.get("photo") else OG_IMAGE
    m = l.get("mine")
    facts = []
    if l.get("lastVisited"):
        facts.append(f"<span>Last visited: {esc(visited_label(l['lastVisited']))}</span>")
    if l.get("address"):
        facts.append(f"<span>{esc(l['address'])}</span>")
    if l.get("website"):
        facts.append(f'<a href="{esc(l["website"])}" target="_blank" rel="noopener">Website</a>')
    facts.append(f'<a href="{esc(directions_url(l))}" target="_blank" rel="noopener">Directions</a>')
    g = l.get("google") or {}
    if g.get("url"):
        facts.append(f'<a href="{esc(g["url"])}" target="_blank" rel="noopener">Google{" " + js_num(g["rating"]) + "★" if g.get("rating") else ""}</a>')
    posted = f'<div class="posted">Review posted {esc(visited_label(l["posted"][:7]))}</div>' if l.get("posted") else ""
    overall = ""
    foot = "Review is mine, from my most recent visit."
    if m:
        overall = (f'<div class="overall"><span class="big">{js_num(m["overall"])}</span><div>{pstars(m["overall"])}'
                   "<small>My overall rating</small></div></div>")
        parts = [f"{name.lower()} {pct}" for _, name, pct in rating_parts(m) if pct]
        joined = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
        foot = f"Ratings and reviews are mine. My overall rating is from the latest visit I gave stars and weighs {joined}."
    photo = (f'<div class="hero-photo"><img src="{esc(l["photo"])}" alt="{esc(l.get("photo_alt") or l["name"])}"></div>' if l.get("photo") else "")
    all_reports = l.get("reports") or []
    top = next((x for x in all_reports if "overall" in (x.get("mine") or {})), None)
    reports = "".join(render_report(l, x, x is top) for x in all_reports)
    extra_css = ".others{margin-top:36px;font-size:.95rem}.others a{color:inherit}"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Astoria.food">
<meta property="og:title" content="{esc(l['name'])} — Astoria.food">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{image}">
<meta name="twitter:card" content="summary_large_image">
{FONTS}
<style>{css}{extra_css}</style>
{GOAT}
{schema(l, first, url)}
</head>
<body>
<header><div class="wrap" id="head"><a class="back" href="/">← All places on Astoria.food</a>
    <div class="kind">{esc(kind_line)}</div>
    <h1>{esc(l['name'])}</h1>
    <div class="facts">{''.join(facts)}</div>
    {posted}
    {overall}</div></header>
<main class="wrap">{photo}<section class="review"><h2>About {esc(l['name'].strip())}</h2><p id="summary">{it(l['review'])}</p></section>{reports}
<p class="others"><a href="/#{esc(first)}">More {esc(section.lower() or 'places')} in Astoria →</a></p></main>
{fold}
<footer><div class="wrap">{esc(foot)} One local's opinions about eating and drinking in Astoria, Oregon — <a href="/">astoria.food</a>.</div></footer>
</body>
</html>
"""


def write_if_changed(path, text):
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
    if old == text:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write(text)
    return True


def build(data, js_warning=""):
    """data is the live site data (what data/site.json holds); js_warning is the text shown with JavaScript off. Returns a list of what changed."""
    changed = []
    if prerender_home(data, js_warning):
        changed.append("index.html")
    if write_if_changed(p("trial.html"), preview_page()):
        changed.append("trial.html")
    css = place_css()
    fold = fold_script()
    listings = page_listings(data)
    ids = set()
    for l in listings:
        ids.add(l["page"])
        if write_if_changed(p("places", l["page"], "index.html"), place_page(l, data, css, fold)):
            changed.append(f"places/{l['page']}/")
    # A renamed listing gets a new address; its old addresses forward to the new one.
    hist_path = p("data", "page_addresses.json")
    hist = json.load(open(hist_path)) if os.path.exists(hist_path) else {}
    for l in listings:
        h = hist.setdefault(l["id"], [])
        if not h or h[-1] != l["page"]:
            if l["page"] in h:
                h.remove(l["page"])
            h.append(l["page"])
    live_pages = {l["id"]: l["page"] for l in listings}
    for lid, h in hist.items():
        if lid not in live_pages:
            continue
        for old in h[:-1]:
            if old in ids:
                continue
            new = f"/places/{live_pages[lid]}/"
            stub = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Moved</title>'
                    f'<link rel="canonical" href="{SITE}{new}"><meta name="robots" content="noindex">'
                    f'<meta http-equiv="refresh" content="0; url={new}"></head>'
                    f'<body><p>This page moved to <a href="{new}">{SITE}{new}</a>.</p></body></html>\n')
            ids.add(old)
            if write_if_changed(p("places", old, "index.html"), stub):
                changed.append(f"places/{old}/ (forwards to {new})")
    # Listings that moved to goonieville.com: their old addresses forward there.
    with open(p("data", "moved_pages.json"), encoding="utf-8") as f:
        moved = json.load(f)
    for old, new in moved.items():
        if old in ids:
            continue
        ids.add(old)
        stub = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Moved to Goonieville</title>'
                f'<link rel="canonical" href="{esc(new)}"><meta name="robots" content="noindex">'
                f'<meta http-equiv="refresh" content="0; url={esc(new)}"></head>'
                f'<body><p>This page moved to <a href="{esc(new)}">{esc(new)}</a>.</p></body></html>\n')
        if write_if_changed(p("places", old, "index.html"), stub):
            changed.append(f"places/{old}/ (forwards to {new})")
    if write_if_changed(hist_path, json.dumps(hist, indent=1, sort_keys=True) + "\n"):
        changed.append("data/page_addresses.json")
    # Remove pages for listings that are gone, unpublished or no longer reviewed.
    if os.path.isdir(p("places")):
        for d in os.listdir(p("places")):
            if d not in ids and os.path.isdir(p("places", d)):
                shutil.rmtree(p("places", d))
                changed.append(f"removed places/{d}/")
    suggest = suggest_page.load()
    if write_if_changed(p(suggest_page.PAGE), suggest_page.page(suggest)):
        changed.append(suggest_page.PAGE)
    urls = [(SITE + "/", data["site"]["updated"])]
    if suggest:
        urls.append((f"{SITE}/{suggest_page.PAGE}", data["site"]["updated"]))
    def lastmod(d):
        d = (d or data["site"]["updated"])[:10]
        return d + "-01" if re.match(r"^\d{4}-\d\d$", d) else d
    urls += [(f"{SITE}/places/{l['page']}/", lastmod(l.get("posted")))
             for l in sorted(listings, key=lambda x: x["page"])]
    sm = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + "".join(f"  <url><loc>{u}</loc><lastmod>{d}</lastmod></url>\n" for u, d in urls) + "</urlset>\n")
    if write_if_changed(p("sitemap.xml"), sm):
        changed.append("sitemap.xml")
    robots = ("User-agent: *\nDisallow: /trial.html\nDisallow: /place.html\nDisallow: /holidays.html\n\n"
              f"Sitemap: {SITE}/sitemap.xml\n")
    if write_if_changed(p("robots.txt"), robots):
        changed.append("robots.txt")
    return changed



