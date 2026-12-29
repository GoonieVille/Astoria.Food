#!/usr/bin/env python3
"""Monthly link check for astoria.food.

Visits every link on the site (listing websites and links in the About,
intro and More sections) and writes reports/links.json with each link's
HTTP status, final URL after redirects, and page title, so the monthly
content update can flag links that are broken or now point somewhere else.
Run by .github/workflows/check-links.yml. Standard library only.
"""
import concurrent.futures as cf, datetime, html, json, pathlib, re, ssl, urllib.error, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "data" / "site.json").read_text())
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
# Sites that refuse automated visits; a failure there is not treated as broken.
SPAM_WORDS = re.compile(r"slot|casino|judi|gacor|togel|betting|poker|besplatno|\bRTP\b|app站|官网", re.I)
BOT_BLOCKERS = ("facebook.com", "instagram.com", "yelp.com", "wikipedia.org",
                "oregonencyclopedia.org", "harpercollins.com", "oregonhikers.org")


def collect():
    links = {}
    def add(url, where): links.setdefault(url, []).append(where)
    def walk(text, where):
        for label, url in re.findall(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", text or ""):
            add(url, f"{where}: {label}")
    for l in DATA.get("entries", []):
        if l.get("website"):
            add(l["website"], f"{l['name']} (website)")
        walk(l.get("review"), l["name"])
    for s in DATA.get("sections", []):
        for t in s.get("intro", []): walk(t, f"{s['name']} intro")
    fest = DATA.get("festivals") or {}
    for t in fest.get("intro", []): walk(t, "Festivals intro")
    for f in fest.get("items", []):
        if f.get("website"):
            add(f["website"], f"{f['name']} (website)")
        walk(f.get("description"), f["name"])
    more = DATA.get("more") or {}
    for t in more.get("intro", []): walk(t, more.get("heading", "More"))
    for pg in more.get("pages", []):
        for b in [pg] + pg.get("sub", []):
            for key in ("paragraphs", "items"):
                for t in b.get(key, []): walk(t, b.get("heading", ""))
    for t in DATA.get("about", []) + DATA.get("notes", []): walk(t, "Intro")
    return links


def check(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=25, context=ssl.create_default_context()) as r:
            body = r.read(400_000).decode("utf-8", "replace")
            m = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
            title = html.unescape(re.sub(r"\s+", " ", m.group(1)).strip())[:200] if m else None
            return {"status": r.status, "final": r.geturl(), "title": title}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "final": e.geturl(), "title": None}
    except Exception as e:  # DNS failure, timeout, TLS error...
        return {"status": None, "final": None, "title": None, "error": f"{type(e).__name__}: {e}"[:200]}


def main():
    links = collect()
    with cf.ThreadPoolExecutor(8) as pool:
        results = dict(zip(links, pool.map(check, links)))
    rows = []
    for url, where in links.items():
        r = results[url]
        blocked = any(d in url for d in BOT_BLOCKERS)
        ok = r["status"] == 200
        spam = bool(r.get("title") and SPAM_WORDS.search(r["title"]))
        verdict = ("SUSPICIOUS (page looks hijacked or spam)" if spam else
                   "ok" if ok else "unverifiable (site blocks bots)" if blocked else "check")
        rows.append({"url": url, "used_in": where, **r, "verdict": verdict})
    out = {"checked": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "summary": {v: sum(1 for x in rows if x["verdict"] == v) for v in {x["verdict"] for x in rows}},
           "links": sorted(rows, key=lambda x: (x["verdict"] == "ok", x["url"]))}
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "links.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(out["summary"])
    for x in rows:
        if x["verdict"] != "ok" and not x["verdict"].startswith("unverifiable"):
            print(f"{x['verdict'].upper()} {x['status'] or x.get('error')}: {x['url']}  ({'; '.join(x['used_in'])})")


if __name__ == "__main__":
    main()
