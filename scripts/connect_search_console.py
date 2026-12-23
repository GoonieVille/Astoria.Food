"""One-time setup, run by the "Connect Google Search Console" GitHub Action.

Search Console's "Add user" screen rejects newer service accounts with "email not found" (a Google bug).
Instead, the analytics service account verifies https://astoria.food/ itself, using Google's
Site Verification API and a small google….html file at the root of the site. Keep that file:
Google re-checks it, and deleting it ends the service account's access.

  token    ask Google for the verification file and write it to the site root
  verify   wait until the file is live, verify, and add the site to the account's Search Console

Needs GSC_SERVICE_ACCOUNT_JSON, and the "Google Search Console API" and "Google Site Verification API"
enabled in the service account's Google Cloud project.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://astoria.food/"
VERIFY = "https://www.googleapis.com/siteVerification/v1"
SITES = "https://www.googleapis.com/webmasters/v3/sites"
SCOPES = ["https://www.googleapis.com/auth/siteverification", "https://www.googleapis.com/auth/webmasters"]


def access_token():
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    creds = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["GSC_SERVICE_ACCOUNT_JSON"]), scopes=SCOPES)
    creds.refresh(Request())
    return creds.token


def call(token, method, url, body=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else b"" if method == "PUT" else None,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def message(err):
    raw = err.read().decode("utf-8", "replace")
    try:
        return json.loads(raw)["error"]["message"]
    except Exception:
        return raw[:300]


def verification_file(token):
    name = call(token, "POST", f"{VERIFY}/token",
                {"verificationMethod": "FILE", "site": {"type": "SITE", "identifier": SITE}})["token"]
    if not re.fullmatch(r"google[0-9a-z]+\.html", name):
        raise SystemExit("Google returned an unexpected verification file name.")
    return name, f"google-site-verification: {name}"


def wait_until_live(name, content):
    for _ in range(40):
        try:
            with urllib.request.urlopen(f"{SITE}{name}?t={int(time.time())}", timeout=30) as r:
                if r.read().decode("utf-8", "replace").strip() == content:
                    return
        except urllib.error.URLError:
            pass
        time.sleep(15)
    raise SystemExit(f"{SITE}{name} is not live after 10 minutes. Run this again once the site has deployed.")


def main(step):
    token = access_token()
    name, content = verification_file(token)
    if step == "token":
        with open(os.path.join(ROOT, name), "w") as f:
            f.write(content + "\n")
        print("Wrote", name)
        return
    wait_until_live(name, content)
    call(token, "POST", f"{VERIFY}/webResource?verificationMethod=FILE", {"site": {"type": "SITE", "identifier": SITE}})
    call(token, "PUT", f"{SITES}/{urllib.parse.quote(SITE, safe='')}")
    levels = {s["siteUrl"]: s["permissionLevel"] for s in call(token, "GET", SITES).get("siteEntry", [])}
    print("Search Console access:", levels)
    if levels.get(SITE) in (None, "siteUnverifiedUser"):
        raise SystemExit("Google did not grant access to the site.")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except urllib.error.HTTPError as e:
        sys.exit(f"Google answered {e.code}: {message(e)}")
