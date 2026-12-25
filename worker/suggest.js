// Receives the "Suggest a place" form and saves each suggestion to content/suggestions/,
// so it shows up in Pages CMS under Suggestions. Runs on Cloudflare Workers.
// See README.md for the settings.

const LIMITS = { name: 120, why: 1000, link: 300 };

// One line of plain text; "why" keeps its line breaks.
const tidy = (value, key) => String(value ?? '').replace(/\r\n/g, '\n')
  .replace(key === 'why' ? /[^\P{C}\n]/gu : /\p{C}/gu, ' ').trim();
const slugify = (s) => s.toLowerCase().replace(/['’]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60);

/** The suggestion as Pages CMS stores it, or { error } saying what to fix. */
export function toSuggestion(data, today) {
  const s = {};
  for (const [key, max] of Object.entries(LIMITS)) {
    s[key] = tidy(data[key], key);
    if (s[key].length > max) return { error: 'One of your answers is too long. Please shorten it.' };
  }
  if (!s.name || !s.why) return { error: 'Please fill in the name and why I should try it.' };
  if (s.link && !/^https?:\/\//i.test(s.link)) s.link = `https://${s.link}`;
  if (s.link && !/^https?:\/\/[^\s/]+\.[^\s]+$/i.test(s.link)) return { error: 'Please check the web address.' };
  return { name: s.name, status: 'New', why: s.why, link: s.link, received: today, notes: '' };
}

async function passesSpamCheck(token, request, env) {
  const res = await fetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ secret: env.TURNSTILE_SECRET, response: token, remoteip: request.headers.get('CF-Connecting-IP') }),
  });
  return (await res.json()).success === true;
}

// What the page's script sends about the browser. Anything else in there is ignored.
const FROM_PAGE = ['timezone', 'languages', 'screen', 'window', 'pixel_ratio', 'touch_points', 'color_scheme', 'came_from',
  'seconds_on_page', 'device_model', 'system_version', 'browser_versions'];

const pacific = (date) => new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Los_Angeles', dateStyle: 'short', timeStyle: 'medium' }).format(date);

/** A readable browser, system and kind of device from the user agent. "Unknown" when it doesn't say. */
export function describe(ua, touchPoints) {
  const first = (list) => list.find(([, pattern]) => pattern.test(ua));
  const browser = first([['Edge', /Edg(?:e|A|iOS)?\/([\d.]+)/], ['Opera', /OPR\/([\d.]+)/], ['Samsung Internet', /SamsungBrowser\/([\d.]+)/],
    ['Firefox', /(?:Firefox|FxiOS)\/([\d.]+)/], ['Chrome', /(?:Chrome|CriOS)\/([\d.]+)/], ['Safari', /Version\/([\d.]+).*Safari/]]);
  // An iPad says it's a Mac, but no Mac has a touch screen.
  const iPad = /iPad/.test(ua) || (/Macintosh/.test(ua) && Number(touchPoints) > 1);
  const system = iPad ? 'iPadOS' : first([['iOS', /iPhone|iPod/], ['Android', /Android/], ['Windows', /Windows/], ['ChromeOS', /CrOS/],
    ['macOS', /Macintosh/], ['Linux', /Linux/]])?.[0];
  const device = iPad || (/Android/.test(ua) && !/Mobile/.test(ua)) ? 'Tablet' : /iPhone|iPod|Mobile/.test(ua) ? 'Phone' : system ? 'Computer' : 'Unknown';
  return { browser: browser ? `${browser[0]} ${ua.match(browser[1])[1]}` : 'Unknown', system: system || 'Unknown', device };
}

// Networks that belong to hosting companies and VPN services, not to homes, phones or offices.
const RELAYS = /cloudflare|akamai|fastly/i;   // these also carry Apple's iCloud Private Relay
const HOSTS = /vpn|mullvad|proton|m247|datacamp|cdn77|tzulo|quadranet|leaseweb|ovh|hetzner|digitalocean|linode|vultr|choopa|contabo|scaleway|amazon|aws|google cloud|microsoft|oracle|hosting|datacenter|data center|server/i;

// The clock time somewhere, for telling whether two time zones agree right now. Null if the name isn't a real one.
const clock = (timeZone, now) => {
  try { return timeZone ? new Intl.DateTimeFormat('sv-SE', { timeZone, dateStyle: 'short', timeStyle: 'short' }).format(now) : null; } catch { return null; }
};

/** Whether the sender seems to hide where they are. Cloudflare knows Tor; a VPN is only ever a guess. */
export function hiding(cf, timezone, now) {
  const network = cf.asOrganization || '';
  const signs = [];
  if (RELAYS.test(network)) signs.push(`network is ${network}, which may be iCloud Private Relay`);
  else if (HOSTS.test(network)) signs.push(`network is ${network}, which looks like a hosting company or VPN`);
  const here = clock(timezone, now);
  const there = clock(cf.timezone, now);
  if (here && there && here !== there) signs.push(`browser is set to ${timezone} but the connection is in ${cf.timezone}`);
  return {
    tor: cf.country === 'T1' ? 'Yes' : 'No',
    vpn_guess: signs.length ? `Possible: ${signs.join('; ')}` : 'No sign of one',
  };
}

/** A short code that is usually the same when the same device writes again. See README.md for its limits. */
export async function clientCode(record) {
  if (!record.screen) return '';   // the page's script didn't run, so there is too little to go on
  const screen = record.screen.split(' x ').sort().join(' x ');   // a phone may be held either way
  const traits = [record.browser.replace(/ [\d.]+$/, ''), record.system, record.device, record.device_model, screen,
    record.pixel_ratio, record.touch_points, record.languages, record.timezone, record.network];
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(traits)));
  return [...new Uint8Array(hash)].slice(0, 4).map((b) => b.toString(16).padStart(2, '0')).join('');
}

/** Save the record in the private store, with any earlier suggestions that look like the same client's. */
async function saveRecord(record, id, env) {
  const name = `${record.sent_pacific} ${id} ${slugify(record.place)}`;
  const code = await clientCode(record);
  if (code) {
    const earlier = (await env.DETAILS.list({ prefix: `client ${code} ` })).keys.map((k) => k.name.slice(`client ${code} `.length));
    Object.assign(record, { client_code: code, times_from_client: earlier.length + 1, earlier_from_client: earlier });
    await env.DETAILS.put(`client ${code} ${name}`, `Details are in the entry named: ${name}`);
  }
  await env.DETAILS.put(name, JSON.stringify(record, null, 2));
}

/** The private record of one suggestion. The IP address is left out on purpose. */
export function toRecord(suggestion, path, sent, request, now) {
  const page = {};
  for (const key of FROM_PAGE) {
    const value = tidy(sent?.[key], key).slice(0, 300);
    if (value) page[key] = value;
  }
  const cf = request.cf || {};
  const ua = tidy(request.headers.get('User-Agent')).slice(0, 500);
  return {
    place: suggestion.name,
    sent_pacific: pacific(now),
    sent_utc: now.toISOString(),
    ...describe(ua, page.touch_points),
    ...hiding(cf, page.timezone, now),
    location: [cf.city, cf.region, cf.postalCode, cf.country === 'T1' ? 'Hidden by Tor' : cf.country].filter(Boolean).join(', '),
    map_point: cf.latitude && cf.longitude ? `${cf.latitude}, ${cf.longitude}` : '',
    network: cf.asOrganization || '',
    ...page,
    connection: [cf.httpProtocol, cf.tlsVersion].filter(Boolean).join(', '),
    user_agent: ua,
    suggestion_file: path,
  };
}

async function save(suggestion, env) {
  const id = crypto.randomUUID().slice(0, 8);
  const path = `content/suggestions/${suggestion.received}-${slugify(suggestion.name) || 'place'}-${id}.json`;
  const bytes = new TextEncoder().encode(JSON.stringify(suggestion, null, 2) + '\n');
  const res = await fetch(`https://api.github.com/repos/${env.REPO}/contents/${path}`, {
    method: 'PUT',
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: 'application/vnd.github+json',
      'User-Agent': 'astoria-food-suggest',
    },
    body: JSON.stringify({ message: 'Add a suggested place', content: btoa(String.fromCharCode(...bytes)) }),
  });
  if (!res.ok) throw new Error(`GitHub answered ${res.status}`);
  return path;
}

// What a visitor sees when their browser sends the form itself, because the page's own script didn't run.
function resultPage(status, message, origin) {
  const [title, text, back] = status === 200
    ? ['Thank you!', 'Your suggestion was sent.', `<a href="${origin}/">Back to Astoria.food</a>`]
    : ['That did not go through', message, "Use your browser's Back button to return to the form."];
  return new Response(`<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${title} | Astoria.food</title>
<style>body{font:18px/1.5 sans-serif;max-width:34rem;margin:15vh auto;padding:0 1.25rem;color:#13262b}a{color:#0f5560}</style></head>
<body><h1>${title}</h1><p>${text}</p><p>${back}</p></body></html>
`, { status, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}

export default {
  async fetch(request, env) {
    const origin = request.headers.get('Origin');
    const allowed = env.ORIGINS.split(' ').includes(origin);
    const headers = allowed ? { 'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Headers': 'Content-Type', Vary: 'Origin' } : {};
    const plainForm = (request.headers.get('Content-Type') || '').startsWith('application/x-www-form-urlencoded');
    const answer = (status, body) => (plainForm && allowed
      ? resultPage(status, body.error, origin)
      : Response.json(body, { status, headers }));

    if (!allowed) return answer(403, { error: 'Not allowed.' });
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers });
    if (request.method !== 'POST') return answer(405, { error: 'Not allowed.' });
    try {
      const body = await request.text();
      if (body.length > 20000) return answer(413, { error: 'That is too long.' });
      let data;
      try { data = plainForm ? Object.fromEntries(new URLSearchParams(body)) : JSON.parse(body); } catch { data = null; }
      if (!data || typeof data !== 'object') return answer(400, { error: 'Please try again.' });
      // Only a robot fills in the hidden box. Say thanks and drop it.
      if (data.fax) return answer(200, { ok: true });
      const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
      const suggestion = toSuggestion(data, today);
      if (suggestion.error) return answer(400, suggestion);
      if (!await passesSpamCheck(data['cf-turnstile-response'], request, env)) {
        return answer(400, { error: 'The spam check did not finish. Please wait for it and send again. If your browser blocks scripts, allow astoria.food, challenges.cloudflare.com and goonievilleoregon.workers.dev first.' });
      }
      const path = await save(suggestion, env);
      try {
        const record = toRecord(suggestion, path, data.details, request, new Date());
        await saveRecord(record, path.slice(-13, -5), env);
      } catch (err) {
        console.error(err);   // the suggestion itself is saved, so the visitor needn't send it again
      }
      return answer(200, { ok: true });
    } catch (err) {
      console.error(err);
      return answer(502, { error: "Sorry, we couldn't save that. Please try again in a few minutes." });
    }
  },
};
