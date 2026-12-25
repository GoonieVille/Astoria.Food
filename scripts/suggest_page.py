"""The "Suggest a place" page (suggest-a-place.html), run from seo.py.

Its wording and its on/off switch are in content/suggest.json, edited in Pages CMS. While it's
switched off, the address forwards to the home page and nothing links to it.

The form goes to the Cloudflare service in worker/, which saves each suggestion to
content/suggestions/ for David to read in Pages CMS. Suggestions are never shown on the site.
"""
import json
import os

import seo

PAGE = "suggest-a-place.html"
# Neither value is secret. See worker/README.md.
SERVICE_URL = "https://astoria-food-suggest.goonievilleoregon.workers.dev"
TURNSTILE_KEY = "0x4AAAAAAHAJEXsBqttgrlYp"

# Used for any wording left blank in Pages CMS.
DEFAULTS = {
    "heading": "Suggest a place",
    "name_label": "Name of the place",
    "why_label": "Why should I try it?",
    "link_label": "Website or menu",
    "button": "Send suggestion",
    "thanks_heading": "Thank you!",
    "home_link": "Suggest a place",
}

CSS = """
  main.wrap{padding:28px 20px 48px}
  main p{max-width:70ch}
  main a{color:light-dark(var(--river),#8fd3dc)}
  .needs{border-left:4px solid var(--buoy);background:var(--card);padding:12px 16px;margin:0 0 24px}
  form{max-width:620px}
  form label{display:block;font-weight:600;margin-top:20px}
  form label span{font-weight:400;color:var(--muted)}
  form input,form textarea{display:block;width:100%;margin-top:6px;padding:11px 14px;border:1px solid light-dark(#7d9093,#5d7f86);border-radius:10px;background:var(--card);color:var(--ink);font:inherit}
  form textarea{resize:vertical}
  .small{font-size:.9rem;color:var(--muted);margin:20px 0}
  .button{margin-top:18px;min-height:48px;padding:12px 22px;border:0;border-radius:10px;background:var(--river);color:#fff;font:inherit;font-weight:600;cursor:pointer}
  .button:hover{background:var(--deep)}
  .button:disabled{opacity:.6;cursor:default}
  #problem{color:light-dark(#b03a24,#ff8a72);font-weight:600}
  #thanks h2{font-size:2.2rem}
  #thanks:focus{outline:none}
  .hp{position:absolute;left:-9999px}
"""


def load():
    """The page's settings, or None while it's switched off."""
    path = seo.p("content", "suggest.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    if not cfg.get("show"):
        return None
    out = {k: v.strip() if isinstance(v, str) else v for k, v in cfg.items()}
    for k, v in DEFAULTS.items():
        out[k] = out.get(k) or v
    return out


def home_line(cfg):
    """The line under the listings on the home page."""
    if not cfg:
        return ""
    text = seo.esc(cfg.get("home_text"))
    return f'<p>{text + " " if text else ""}<a href="/{PAGE}">{seo.esc(cfg["home_link"])}</a></p>'


def page(cfg):
    if not cfg:
        return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Astoria.food</title>'
                f'<link rel="canonical" href="{seo.SITE}/"><meta name="robots" content="noindex">'
                '<meta http-equiv="refresh" content="0; url=/"></head>'
                f'<body><p>Go to <a href="/">{seo.SITE}</a>.</p></body></html>\n')
    esc, url = seo.esc, f"{seo.SITE}/{PAGE}"
    title = f"{cfg['heading']} | Astoria.food"
    desc = "Tell Astoria.food about a place to eat or drink in Astoria, Oregon."
    small = f'<p class="small">{seo.md(cfg["privacy"])}</p>' if cfg.get("privacy") else ""
    thanks = f"<p>{seo.md(cfg['thanks'])}</p>" if cfg.get("thanks") else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<!-- Built by scripts/suggest_page.py. Change the wording in Pages CMS, not here. -->
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Astoria.food">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{seo.OG_IMAGE}">
{seo.FONTS}
<style>{seo.place_css()}{CSS}</style>
{seo.GOAT}
</head>
<body>
<header><div class="wrap"><a class="back" href="/">← All places on Astoria.food</a>
    <h1>{esc(cfg['heading'])}</h1></div></header>
<main class="wrap">
<noscript><p class="needs">This form needs JavaScript for its spam check. If your browser blocks scripts, please allow astoria.food, challenges.cloudflare.com and goonievilleoregon.workers.dev (which receives the form), then reload the page before you fill it in.</p></noscript>
<form id="suggest" action="{SERVICE_URL}" method="post">
{seo.paras(cfg.get("intro"))}
<label for="name">{esc(cfg['name_label'])}</label><input id="name" name="name" required maxlength="120" autocomplete="off">
<label for="why">{esc(cfg['why_label'])}</label><textarea id="why" name="why" rows="5" required maxlength="1000"></textarea>
<label for="link">{esc(cfg['link_label'])} <span>(optional)</span></label><input id="link" name="link" inputmode="url" maxlength="300" autocomplete="off" autocapitalize="none" spellcheck="false">
<div class="hp" aria-hidden="true"><label for="fax">Leave this empty</label><input id="fax" name="fax" tabindex="-1" autocomplete="off"></div>
{small}
<div class="cf-turnstile" data-sitekey="{TURNSTILE_KEY}" data-size="flexible"></div>
<button type="submit" class="button">{esc(cfg['button'])}</button>
<p id="problem" role="alert"></p>
</form>
<div id="thanks" tabindex="-1" hidden><h2>{esc(cfg['thanks_heading'])}</h2>{thanks}<button type="button" class="button" id="another">Suggest another</button></div>
</main>
<footer><div class="wrap">One local's opinions about eating and drinking in Astoria, Oregon — <a href="/">astoria.food</a>.</div></footer>
<script src="/suggest.js?v=2"></script>
<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>
</body>
</html>
"""
