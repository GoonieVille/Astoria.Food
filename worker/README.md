# The service behind "Suggest a place"

A static site can't receive a form, so this small Cloudflare Worker does. It checks each suggestion,
asks Cloudflare Turnstile whether the sender is a robot, and saves it to `content/suggestions/` as
New, where it shows up in Pages CMS under Suggestions. It never adds a listing to the site.

It works the same way as the one behind goonieville.com's "Suggest an event" form, and runs as
`astoria-food-suggest` in the same Cloudflare account, which deploys this folder whenever main changes.

It asks for no names, email addresses or phone numbers, because the repository is public.

## Details about the sender

With each suggestion the Worker also records the time, browser, device, language, screen size, network
provider and approximate location. These never go in the repository. They are in the Worker's private
store in Cloudflare (Storage & databases > Workers KV), one entry per suggestion, named by time and place.
The location comes from the
sender's connection, so it's a town or a provider's hub, not an address. `tor` comes from Cloudflare.
`vpn_guess` is only a guess, from the network's name and from a browser clock that doesn't match the location.
The sender's IP address isn't kept. The note above the form's button tells visitors about this, so change
that note (in Pages CMS) if what's recorded changes.

## Settings

- `TURNSTILE_SECRET` (secret): from the Turnstile widget shared with goonieville.com. The widget's list
  of hostnames has to include astoria.food.
- `GITHUB_TOKEN` (secret): a fine-grained token for this repository only, with Contents set to read and
  write. When it runs out the form stops saving, so replace it before then.
- `REPO` and `ORIGINS`: in `wrangler.toml`.

The Worker's address and the Turnstile site key are in `scripts/suggest_page.py`. The switch that shows
or hides the page is in Pages CMS, under Suggest a place.
