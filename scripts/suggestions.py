"""Keep the visitors' suggestions in content/suggestions/ in order for Pages CMS.

Run by .github/workflows/suggestions.yml when a suggestion arrives or is edited, and by the Accept and
Reject buttons in Pages CMS. For each suggestion it fills in:
- times_suggested  how many suggestions name the same place, small spelling differences aside
- decided          the day it was accepted or rejected

What Pages CMS sends with a button is read from GitHub's event file and never put in the workflow's env,
because it holds the email address of whoever pressed the button and the logs are public. Nothing in it is
trusted: the button must be one listed here, and the suggestion must be an existing file.
"""
import difflib
import glob
import json
import os
import re
import unicodedata

from build_site import TODAY, dump, load, p

BUTTONS = {"accept": "Accepted", "reject": "Rejected"}


def place_key(name):
    """The name without case, accents, punctuation, spaces or a leading "the"."""
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"^\s*the\s+", "", s))


def same_place(a, b):
    """True for the same name, a likely misspelling, or one name that starts with the other (Fort George Brewery)."""
    if not a or not b:
        return False
    short, long = sorted((a, b), key=len)
    if a == b or (len(short) >= 6 and long.startswith(short)):
        return True
    return len(short) >= 5 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.85


def refresh(folder):
    files = sorted(glob.glob(os.path.join(folder, "*.json")))
    items = [(f, load(f)) for f in files]
    keys = [place_key(s.get("name")) for _, s in items]
    for (path, s), key in zip(items, keys):
        s["times_suggested"] = max(1, sum(same_place(key, k) for k in keys))
        if s.get("status") not in BUTTONS.values():
            s["decided"] = ""
        elif not s.get("decided"):
            s["decided"] = TODAY
        dump(path, s)


def press(folder, payload):
    button, wanted = payload["action"]["name"], payload["context"]["path"]
    if button not in BUTTONS:
        raise SystemExit("Unknown button.")
    path = next((f for f in glob.glob(os.path.join(folder, "*.json"))
                 if f"content/suggestions/{os.path.basename(f)}" == wanted), None)
    if not path:
        raise SystemExit("That suggestion isn't in content/suggestions.")
    s = load(path)
    if s.get("status") != BUTTONS[button]:
        s.update(status=BUTTONS[button], decided="")
        dump(path, s)


def main():
    folder = p("content", "suggestions")
    event = load(os.environ.get("GITHUB_EVENT_PATH", ""), {}) or {}
    payload = (event.get("inputs") or {}).get("payload")
    if payload:
        press(folder, json.loads(payload))
    refresh(folder)


if __name__ == "__main__":
    main()
