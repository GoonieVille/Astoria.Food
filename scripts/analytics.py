"""Weekly site analytics for astoria.food, run by the "Weekly analytics" GitHub Action every Saturday.

Collects numbers from four places and writes reports/analytics.json (data) and reports/analytics.md
(a short readable summary). The Saturday morning brief reads the summary from the public repo.

Secrets (GitHub repo settings → Secrets and variables → Actions). Any that are missing are skipped:
  GOATCOUNTER_API_KEY        GoatCounter API key with permission to read statistics
  BING_WEBMASTER_API_KEY     Bing Webmaster Tools API key
  GSC_SERVICE_ACCOUNT_JSON   the whole JSON key file of a Google Cloud service account with access to
                             astoria.food in Search Console (see scripts/connect_search_console.py)
  CLOUDFLARE_API_TOKEN       Cloudflare API token with one permission: Account > Account Analytics > Read
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOAT = "https://astoriafood.goatcounter.com/api/v0"
GSC_SITES = ["sc-domain:astoria.food", "https://astoria.food/"]   # first one the account can read is used
BING_SITE = "https://astoria.food/"
CLOUDFLARE_ACCOUNT = "2df4bcdd7031d8558f7792b669e3d5df"   # not a secret: it's in the dashboard's web addresses
CLOUDFLARE_WORKER = "astoria-food-suggest"
TODAY = datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date()
LABELS = {"directions": "Directions", "google": "Google rating", "travelocity": "Travelocity", "website": "Website"}


def get_json(url, headers=None, data=None, method=None):
    req = urllib.request.Request(url, headers=headers or {}, data=data, method=method)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def names():
    try:
        data = json.load(open(os.path.join(ROOT, "data", "site.json")))
    except Exception:
        return {}
    return {e["id"]: e["name"] for e in data.get("entries", [])}


def week(end):
    """7 days ending on `end` (inclusive) and the 7 days before that."""
    start = end - datetime.timedelta(days=6)
    return (start, end), (start - datetime.timedelta(days=7), start - datetime.timedelta(days=1))


def pct(now, before):
    if now is None or not before:
        return None
    return round((now - before) / before * 100)


# ---------------- GoatCounter ----------------
def goatcounter(key):
    h = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    (s, e), (ps, pe) = week(TODAY - datetime.timedelta(days=1))

    problems = []

    def q(path, start, end, **extra):
        params = {"start": start.isoformat() + "T00:00:00Z", "end": end.isoformat() + "T23:59:59Z", **extra}
        for wait in (5, 15, None):   # GoatCounter sometimes refuses a request that works a moment later
            try:
                return get_json(f"{GOAT}{path}?{urllib.parse.urlencode(params)}", h)
            except urllib.error.HTTPError as err:
                if wait:
                    time.sleep(wait)
                    continue
                problems.append(f"{path}: {err.code} {err.read().decode('utf-8', 'replace')[:120]}")
                return {}

    def views(t):
        """Page views alone: GoatCounter's total also counts button taps. None if the request failed."""
        return t["total"] - t.get("total_events", 0) if "total" in t else None

    tot = q("/stats/total", s, e)
    prev = q("/stats/total", ps, pe)
    hits = q("/stats/hits", s, e, limit=100).get("hits", [])
    refs = q("/stats/toprefs", s, e, limit=10).get("stats", [])
    if len(problems) == 4:
        raise RuntimeError("; ".join(problems))
    nm = names()
    pages, clicks = [], []
    for x in hits:
        if x.get("event"):
            kind, _, pid = (x.get("path") or "").partition("/")
            clicks.append({"what": LABELS.get(kind, kind), "place": nm.get(pid, pid), "count": x.get("count", 0)})
        else:
            pages.append({"path": x.get("path"), "title": x.get("title") or "", "count": x.get("count", 0)})
    daily = [{"day": d.get("day"), "views_and_taps": d.get("daily", 0)} for d in tot.get("stats", [])]
    return {
        "period": f"{s} to {e}",
        "views": views(tot),
        "views_prev_week": views(prev),
        "change_pct": pct(views(tot), views(prev)),
        "clicks_total": tot.get("total_events"),
        "daily": daily,
        "top_pages": sorted(pages, key=lambda x: -x["count"])[:8],
        "top_clicks": sorted(clicks, key=lambda x: -x["count"])[:8],
        "problems": problems,
        "top_referrers": sorted(({"name": r.get("name") or "(direct / unknown)", "count": r.get("count", 0)} for r in refs), key=lambda x: -x["count"])[:8],
    }


# ---------------- Google Search Console ----------------
def gsc(sa_json):
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request

    creds = service_account.Credentials.from_service_account_info(
        json.loads(sa_json), scopes=["https://www.googleapis.com/auth/webmasters.readonly"])
    creds.refresh(Request())
    h = {"Authorization": f"Bearer {creds.token}", "Content-Type": "application/json"}
    api = "https://www.googleapis.com/webmasters/v3/sites"
    readable = {x["siteUrl"] for x in get_json(api, h).get("siteEntry", []) if x.get("permissionLevel") != "siteUnverifiedUser"}
    site = next((x for x in GSC_SITES if x in readable), None)
    if not site:
        raise RuntimeError("the service account has no access to astoria.food in Search Console yet")
    url = f"{api}/{urllib.parse.quote(site, safe='')}/searchAnalytics/query"
    (s, e), (ps, pe) = week(TODAY - datetime.timedelta(days=3))   # Google's data runs 2–3 days behind

    def q(start, end, dims=None, limit=10):
        body = {"startDate": start.isoformat(), "endDate": end.isoformat(), "rowLimit": limit}
        if dims:
            body["dimensions"] = dims
        return get_json(url, h, json.dumps(body).encode(), "POST").get("rows", [])

    def totals(rows):
        r = rows[0] if rows else {}
        return {"clicks": int(r.get("clicks", 0)), "impressions": int(r.get("impressions", 0)),
                "ctr_pct": round(r.get("ctr", 0) * 100, 1), "avg_position": round(r.get("position", 0), 1) if r else None}

    now, before = totals(q(s, e)), totals(q(ps, pe))
    row = lambda r: {"key": r["keys"][0], "clicks": int(r.get("clicks", 0)), "impressions": int(r.get("impressions", 0)),
                     "position": round(r.get("position", 0), 1)}
    return {
        "period": f"{s} to {e}",
        **now,
        "clicks_prev_week": before["clicks"], "impressions_prev_week": before["impressions"],
        "top_queries": [row(r) for r in q(s, e, ["query"], 10)],
        "top_pages": [row(r) for r in q(s, e, ["page"], 8)],
    }


# ---------------- Bing Webmaster Tools ----------------
def bing_date(v):
    m = re.search(r"/Date\((\d+)", str(v))
    return datetime.datetime.utcfromtimestamp(int(m.group(1)) / 1000).date() if m else None


def bing(key):
    base = "https://ssl.bing.com/webmaster/api.svc/json"
    qs = lambda: urllib.parse.urlencode({"siteUrl": BING_SITE, "apikey": key})
    traffic = get_json(f"{base}/GetRankAndTrafficStats?{qs()}").get("d") or []
    (s, e), (ps, pe) = week(TODAY - datetime.timedelta(days=1))
    def sums(a, b):
        rows = [r for r in traffic if (d := bing_date(r.get("Date"))) and a <= d <= b]
        return sum(r.get("Clicks", 0) for r in rows), sum(r.get("Impressions", 0) for r in rows)
    c, i = sums(s, e)
    pc, pi = sums(ps, pe)
    queries = get_json(f"{base}/GetQueryStats?{qs()}").get("d") or []
    latest = max((bing_date(r.get("Date")) for r in queries), default=None)
    top = [r for r in queries if bing_date(r.get("Date")) == latest]
    top.sort(key=lambda r: (-r.get("Clicks", 0), -r.get("Impressions", 0)))
    return {
        "period": f"{s} to {e}",
        "clicks": c, "impressions": i, "clicks_prev_week": pc, "impressions_prev_week": pi,
        "top_queries": [{"key": r.get("Query"), "clicks": r.get("Clicks", 0), "impressions": r.get("Impressions", 0),
                         "position": r.get("AvgImpressionPosition")} for r in top[:10]],
        "queries_week_of": latest.isoformat() if latest else None,
    }


# ---------------- Cloudflare (the "Suggest a place" form) ----------------
# The site itself is on GitHub Pages, so Cloudflare sees only the form: its spam check and the service it sends to.
def cloudflare(token):
    h = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    week_ago = now - datetime.timedelta(days=7) + datetime.timedelta(minutes=5)   # some plans keep only 7 days

    def q(dataset, fields, start, end, only):
        iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
        query = (f'{{ viewer {{ accounts(filter: {{accountTag: "{CLOUDFLARE_ACCOUNT}"}}) {{ {dataset}(limit: 100, filter: '
                 f'{{datetime_geq: "{iso(start)}", datetime_lt: "{iso(end)}", {only}}}) {{ {fields} }} }} }} }}')
        d = get_json("https://api.cloudflare.com/client/v4/graphql", h, json.dumps({"query": query}).encode(), "POST")
        if d.get("errors"):
            raise RuntimeError("; ".join(str(x.get("message")) for x in d["errors"])[:200])
        accounts = d["data"]["viewer"]["accounts"]
        if not accounts:
            raise RuntimeError("the token can't read this Cloudflare account")
        return accounts[0][dataset]

    def service(start, end):
        rows = q("workersInvocationsAdaptive", "sum { requests errors }", start, end, f'scriptName: "{CLOUDFLARE_WORKER}"')
        return {k: sum(r["sum"][k] for r in rows) for k in ("requests", "errors")}

    def spam_check():
        # The spam check is shared with goonieville.com, so count only the ones shown on this site.
        rows = q("turnstileAdaptiveGroups", "count dimensions { eventType }", week_ago, now, 'hostname: "astoria.food"')
        n = {r["dimensions"]["eventType"]: r["count"] for r in rows}
        return {"shown": n.get("challenge_issued", 0),
                "passed": n.get("challenge_non_interactive_solved", 0) + n.get("challenge_interactive_solved", 0), "events": n}

    out, problems = {"period": f"{week_ago.date()} to {now.date()}"}, []
    parts = {"service": lambda: service(week_ago, now),
             "service_prev_week": lambda: service(week_ago - datetime.timedelta(days=7), week_ago),
             "spam_check": spam_check}
    for name, fn in parts.items():
        try:
            out[name] = fn()
        except urllib.error.HTTPError as err:
            problems.append(f"{name}: {err.code} {err.read().decode('utf-8', 'replace')[:120]}")
        except Exception as err:
            problems.append(f"{name}: {err}")
    if len(problems) == len(parts):
        raise RuntimeError("; ".join(problems))
    out["problems"] = [p.replace(token, "***") for p in problems]
    return out


# ---------------- summary ----------------
def change(now, before):
    p = pct(now, before)
    return "" if p is None else f" ({'+' if p >= 0 else ''}{p}% vs. the week before)"


def summary(out):
    L = [f"# astoria.food — weekly analytics ({out['generated']})", ""]
    g = out.get("goatcounter")
    L.append("## Visits (GoatCounter)")
    if isinstance(g, dict) and "views" in g:
        if g["views"] is None:
            L.append(f"- {g['period']}: page views and button taps not available (GoatCounter didn't answer).")
        else:
            L.append(f"- {g['period']}: **{g['views']} page views**{change(g['views'], g['views_prev_week'])}; {g['clicks_total']} button taps.")
        if g["top_pages"]:
            L.append("- Top pages: " + "; ".join(f"{p['title'] or p['path']} ({p['count']})" for p in g["top_pages"][:5]))
        if g["top_referrers"]:
            L.append("- Came from: " + "; ".join(f"{r['name']} ({r['count']})" for r in g["top_referrers"][:5]))
        if g["top_clicks"]:
            L.append("- Most-tapped buttons: " + "; ".join(f"{c['what']} for {c['place']} ({c['count']})" for c in g["top_clicks"][:5]))
        if g.get("problems"):
            L.append("- Some GoatCounter numbers failed: " + "; ".join(g["problems"]))
    else:
        L.append(f"- Not available: {g}")
    for key, title in (("google", "Google Search"), ("bing", "Bing")):
        s = out.get(key)
        L += ["", f"## {title}"]
        if isinstance(s, dict) and "clicks" in s:
            L.append(f"- {s['period']}: **{s['clicks']} clicks** from search{change(s['clicks'], s['clicks_prev_week'])}, "
                     f"shown in results {s['impressions']} times{change(s['impressions'], s['impressions_prev_week'])}"
                     + (f", average position {s['avg_position']}" if s.get("avg_position") else "") + ".")
            if s.get("top_queries"):
                L.append("- Top searches: " + "; ".join(f"\"{q['key']}\" ({q['clicks']} clicks / {q['impressions']} views)" for q in s["top_queries"][:6]))
            if s.get("top_pages"):
                L.append("- Top pages in search: " + "; ".join(f"{p['key'].replace('https://astoria.food', '') or '/'} ({p['clicks']}/{p['impressions']})" for p in s["top_pages"][:5]))
            if not s.get("top_queries") and not s.get("impressions"):
                L.append("- No search data yet (normal for the first few weeks).")
        else:
            L.append(f"- Not available: {s}")
    c = out.get("cloudflare")
    L += ["", "## Suggest a place form (Cloudflare)"]
    if isinstance(c, dict):
        if "service" in c:
            n = c["service"]
            L.append(f"- {c['period']}: the form's service got **{n['requests']} requests**"
                     f"{change(n['requests'], c.get('service_prev_week', {}).get('requests'))}, with {n['errors']} errors.")
        if "spam_check" in c:
            L.append(f"- Spam check: loaded {c['spam_check']['shown']} times, passed {c['spam_check']['passed']}.")
        if c["problems"]:
            L.append("- Some Cloudflare numbers failed: " + "; ".join(c["problems"]))
    else:
        L.append(f"- Not available: {c}")
    L += ["", "Google's numbers run about 3 days behind; Bing updates in weekly batches."]
    return "\n".join(L) + "\n"


def main():
    out = {"generated": TODAY.isoformat()}
    sources = [("goatcounter", "GOATCOUNTER_API_KEY", goatcounter), ("google", "GSC_SERVICE_ACCOUNT_JSON", gsc),
               ("bing", "BING_WEBMASTER_API_KEY", bing), ("cloudflare", "CLOUDFLARE_API_TOKEN", cloudflare)]
    for name, env, fn in sources:
        secret = os.environ.get(env, "").strip()
        if not secret:
            out[name] = f"skipped — the {env} secret isn't set up yet"
            continue
        try:
            out[name] = fn(secret)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            out[name] = f"error {e.code}: {body}"
        except Exception as e:
            out[name] = f"error: {type(e).__name__}: {e}"
        if isinstance(out[name], str):
            out[name] = out[name].replace(secret, "***")   # never write a key into the report
        print(name, "ok" if isinstance(out[name], dict) else out[name])
    os.makedirs(os.path.join(ROOT, "reports"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "reports", "analytics.json"), "w"), indent=1)
    open(os.path.join(ROOT, "reports", "analytics.md"), "w").write(summary(out))
    print(summary(out))


if __name__ == "__main__":
    sys.exit(main())
