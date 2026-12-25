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
      await save(suggestion, env);
      return answer(200, { ok: true });
    } catch (err) {
      console.error(err);
      return answer(502, { error: "Sorry, we couldn't save that. Please try again in a few minutes." });
    }
  },
};
