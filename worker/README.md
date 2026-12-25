# The service behind "Suggest a place"

A static site can't receive a form, so this small Cloudflare Worker does. It checks each suggestion,
asks Cloudflare Turnstile whether the sender is a robot, and saves it to `content/suggestions/` as
New, where it shows up in Pages CMS under Suggestions. It never adds a listing to the site.

It works the same way as the one behind goonieville.com's "Suggest an event" form, and runs as
`astoria-food-suggest` in the same Cloudflare account, which deploys this folder whenever main changes.

It keeps no names, email addresses or phone numbers: the repository is public, so the form doesn't ask for them.

## Settings

- `TURNSTILE_SECRET` (secret): from the Turnstile widget shared with goonieville.com. The widget's list
  of hostnames has to include astoria.food.
- `GITHUB_TOKEN` (secret): a fine-grained token for this repository only, with Contents set to read and
  write. When it runs out the form stops saving, so replace it before then.
- `REPO` and `ORIGINS`: in `wrangler.toml`.

The Worker's address and the Turnstile site key are in `scripts/suggest_page.py`. The switch that shows
or hides the page is in Pages CMS, under Suggest a place.
