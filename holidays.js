/* Holiday decorations for Astoria.food.
 *
 * The holidays themselves are edited in Pages CMS ("Holidays" → content/holidays.json):
 * a master on/off switch, and for each holiday its date rule, days up early / down late,
 * icon, light colors, and an on/off switch.
 *
 * Static only: nothing moves or blinks. Decorations are drawn on top of the header and never
 * change the page layout. When holidays overlap, every one of them gets something: the string
 * of lights at the top mixes their colors and each holiday adds its own small icon to the
 * skyline. A line under "Last updated" names today's holidays.
 *
 * Preview another day with ?date=2027-07-04, or hide everything with ?holiday=off.
 */
(function () {
  'use strict';

  // ---------- date helpers (all dates are plain calendar days in Pacific time) ----------
  const pacificToday = () => {
    const p = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
    return p; // YYYY-MM-DD
  };
  const D = (y, m, d) => new Date(Date.UTC(y, m - 1, d));
  const iso = dt => dt.toISOString().slice(0, 10);
  const add = (dt, n) => new Date(dt.getTime() + n * 86400000);
  const nthWeekday = (y, m, weekday, n) => {          // n-th weekday (0=Sun) of month; n=-1 for last
    if (n > 0) { const first = D(y, m, 1); return add(first, ((weekday - first.getUTCDay() + 7) % 7) + (n - 1) * 7); }
    const last = D(y, m + 1, 0); return add(last, -((last.getUTCDay() - weekday + 7) % 7));
  };
  const easter = y => {                                // Anonymous Gregorian algorithm
    const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25),
      g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4,
      l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451), mo = Math.floor((h + l - 7 * m + 114) / 31),
      da = ((h + l - 7 * m + 114) % 31) + 1;
    return D(y, mo, da);
  };
  // Equinoxes and solstices (Meeus, accurate to well under an hour), as a Pacific calendar date.
  const season = (y, which) => {
    const Y = (y - 2000) / 1000;
    const c = [[2451623.80984, 365242.37404, 0.05169, -0.00411, -0.00057], [2451716.56767, 365241.62603, 0.00325, 0.00888, -0.00030],
               [2451810.21715, 365242.01767, -0.11575, 0.00337, 0.00078], [2451900.05952, 365242.74049, -0.06223, -0.00823, 0.00032]][which];
    const jde = c[0] + c[1] * Y + c[2] * Y * Y + c[3] * Y ** 3 + c[4] * Y ** 4;
    const ms = (jde - 2440587.5) * 86400000;
    const p = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(ms));
    const [yy, mm, dd] = p.split('-').map(Number); return D(yy, mm, dd);
  };
  const WEEKDAYS = { sun: 0, mon: 1, tue: 2, wed: 3, thu: 4, fri: 5, sat: 6 };
  const SEASONS = { spring: 0, summer: 1, fall: 2, winter: 3 };

  // One holiday from content/holidays.json -> the date ranges it covers in year y.
  function rangesFor(h, y) {
    const before = +h.days_before || 0, after = +h.days_after || 0, len = Math.max(1, +h.length || 1);
    const span = dt => dt ? [[add(dt, -before), add(dt, len - 1 + after)]] : [];
    switch (h.when) {
      case 'fixed': return span(h.month && h.day ? D(y, +h.month, +h.day) : null);
      case 'nth_weekday': {
        if (!h.month || !(h.weekday in WEEKDAYS)) return [];
        const n = h.nth === 'last' ? -1 : +h.nth || 1;
        return span(add(nthWeekday(y, +h.month, WEEKDAYS[h.weekday], n), +h.offset || 0));
      }
      case 'easter': return span(add(easter(y), +h.offset || 0));
      case 'season': return h.season in SEASONS ? span(season(y, SEASONS[h.season])) : [];
      case 'month': return h.month ? [[add(D(y, +h.month, 1), -before), add(D(y, +h.month + 1, 0), after)]] : [];
      case 'dates': return (h.dates || []).filter(d => /^\d{4}-\d\d-\d\d$/.test(d) && +d.slice(0, 4) === y)
                                       .flatMap(d => span(D(+d.slice(0, 4), +d.slice(5, 7), +d.slice(8, 10))));
      default: return [];
    }
  }

  // ---------- icons (drawn around 0,0, roughly 28 units across) ----------
  const W = '#f2f7f6', DK = '#123', G = '#2fa35a', R = '#e23b3b', Y = '#f2c230';
  const ICONS = {
    burst: `<g stroke="${Y}" stroke-width="2" stroke-linecap="round"><path d="M0-13V-6M0 6V13M-13 0H-6M6 0H13M-9-9l5 5M4 4l5 5M9-9l-5 5M-4 4l-5 5"/></g><circle r="3" fill="${W}"/>`,
    fireworks: `<g stroke-width="2" stroke-linecap="round"><path stroke="${R}" d="M0-14V-7M0 7V14M-14 0H-7M7 0H14"/><path stroke="#4a7fdf" d="M-10-10l4 4M6 6l4 4M10-10l-4 4M-6 6l-4 4"/></g><circle r="2.5" fill="${W}"/>`,
    dove: `<path d="M-12 2 C-6 -6 2 -6 6 -2 L13 -6 L10 0 C8 6 0 9 -6 6 L-12 9 L-9 3Z" fill="${W}"/><circle cx="7" cy="-3" r="1" fill="${DK}"/>`,
    flag: `<path d="M-10-12V14" stroke="${W}" stroke-width="1.6"/><rect x="-9" y="-12" width="20" height="13" fill="${W}"/><g fill="${R}"><rect x="-9" y="-12" width="20" height="2"/><rect x="-9" y="-8" width="20" height="2"/><rect x="-9" y="-4" width="20" height="2"/><rect x="-9" y="0" width="20" height="1"/></g><rect x="-9" y="-12" width="9" height="7" fill="#3c5aa6"/>`,
    halfstaff: `<path d="M-10-14V14" stroke="${W}" stroke-width="1.6"/><rect x="-9" y="-4" width="20" height="13" fill="${W}"/><g fill="${R}"><rect x="-9" y="-4" width="20" height="2"/><rect x="-9" y="0" width="20" height="2"/><rect x="-9" y="4" width="20" height="2"/></g><rect x="-9" y="-4" width="9" height="7" fill="#3c5aa6"/>`,
    poppy: `<g fill="${R}"><circle cx="-5" cy="-4" r="6"/><circle cx="5" cy="-4" r="6"/><circle cx="-5" cy="5" r="6"/><circle cx="5" cy="5" r="6"/></g><circle r="3.5" fill="#111"/>`,
    star: `<path d="M0-13 L3.8-4 L13-4 L5.6 2 L8.4 12 L0 6 L-8.4 12 L-5.6 2 L-13-4 L-3.8-4Z" fill="${W}"/>`,
    hardhat: `<path d="M-11 4 A11 11 0 0 1 11 4Z" fill="${Y}"/><rect x="-14" y="4" width="28" height="4" rx="2" fill="${Y}"/><path d="M0-7V4" stroke="#c9a227" stroke-width="2"/>`,
    compass: `<circle r="12" fill="none" stroke="${W}" stroke-width="2"/><path d="M0-9 L3 0 L0 9 L-3 0Z" fill="${R}"/><circle r="1.6" fill="${W}"/>`,
    pie: `<path d="M-13 6 L13 6 L0-12Z" fill="#d9822b"/><path d="M-13 6 L13 6 L12 9 L-12 9Z" fill="#a0522d"/><path d="M-5 0 h4 M2-3 h3" stroke="#f2c230" stroke-width="1.5"/>`,
    gift: `<rect x="-11" y="-4" width="22" height="16" fill="${R}"/><rect x="-13" y="-9" width="26" height="6" fill="${R}"/><path d="M0-9V12M-13-6H13" stroke="${Y}" stroke-width="3"/><path d="M0-9 C-6-16 -10-10 0-9 C10-10 6-16 0-9Z" fill="none" stroke="${Y}" stroke-width="2"/>`,
    wreath: `<circle r="10" fill="none" stroke="${G}" stroke-width="5"/><circle cx="-6" cy="-6" r="1.8" fill="${R}"/><circle cx="7" cy="-3" r="1.8" fill="${R}"/><circle cx="-2" cy="9" r="1.8" fill="${R}"/>`,
    heart: `<path d="M0 12 C-16 2 -12 -11 -5 -11 C-2 -11 0 -9 0 -7 C0 -9 2 -11 5 -11 C12 -11 16 2 0 12Z" fill="${R}"/>`,
    tree: `<path d="M0-14 L11 4 L-11 4Z" fill="${G}"/><path d="M0-6 L13 12 L-13 12Z" fill="${G}"/><rect x="-2" y="12" width="4" height="4" fill="#8d5524"/>`,
    shamrock: `<g fill="${G}"><circle cx="0" cy="-6" r="6"/><circle cx="-6" cy="2" r="6"/><circle cx="6" cy="2" r="6"/></g><path d="M0 2 Q2 10 6 14" stroke="${G}" stroke-width="2.5" fill="none"/>`,
    mask: `<path d="M-14-4 C-8-10 8-10 14-4 C12 6 4 8 0 3 C-4 8 -12 6 -14-4Z" fill="#8e44ad"/><ellipse cx="-6" cy="-2" rx="3" ry="2" fill="#123"/><ellipse cx="6" cy="-2" rx="3" ry="2" fill="#123"/><path d="M12-6 L18-14" stroke="${Y}" stroke-width="2"/>`,
    pumpkin: `<ellipse cx="-5" cy="2" rx="7" ry="10" fill="#e67e22"/><ellipse cx="5" cy="2" rx="7" ry="10" fill="#e67e22"/><ellipse cy="2" rx="6" ry="10.5" fill="#f39c12"/><rect x="-1.5" y="-12" width="3" height="5" fill="${G}"/><path d="M-5-1 l3 3 h-3z M5-1 l-3 3 h3z M-5 6 q5 4 10 0" fill="#123" stroke="#123" stroke-width="1"/>`,
    mustache: `<path d="M0-1 C-3-6 -9-6 -12-1 C-14 3 -18 2 -18 -1 C-16 6 -6 8 0 3 C6 8 16 6 18 -1 C18 2 14 3 12 -1 C9-6 3-6 0-1Z" fill="#3b2a1a" stroke="${W}" stroke-width=".8"/>`,
    egg: `<ellipse rx="10" ry="13" fill="#b5e3f5"/><path d="M-10-2 Q-5-6 0-2 T10-2" stroke="#f28cb4" stroke-width="2.5" fill="none"/><path d="M-9 5 Q-4 1 0 5 T9 5" stroke="#fff1a8" stroke-width="2.5" fill="none"/>`,
    holi: `<circle cx="-7" cy="-5" r="6" fill="#e91e63" opacity=".9"/><circle cx="6" cy="-6" r="5" fill="#ffeb3b" opacity=".9"/><circle cx="-2" cy="5" r="6" fill="#2196f3" opacity=".9"/><circle cx="9" cy="5" r="4" fill="#4caf50" opacity=".9"/><circle cx="-11" cy="6" r="3" fill="#ff9800"/>`,
    lantern: `<path d="M0-16V-12" stroke="${Y}" stroke-width="1.5"/><rect x="-6" y="-12" width="12" height="3" fill="${Y}"/><ellipse cy="0" rx="11" ry="10" fill="${R}"/><rect x="-6" y="9" width="12" height="3" fill="${Y}"/><path d="M0 12V18" stroke="${Y}" stroke-width="2"/><path d="M-4-8V8M4-8V8" stroke="#b71c1c" stroke-width="1"/>`,
    paw: `<g fill="${W}"><ellipse cy="5" rx="7" ry="6"/><circle cx="-8" cy="-3" r="3"/><circle cx="-3" cy="-9" r="3"/><circle cx="3" cy="-9" r="3"/><circle cx="8" cy="-3" r="3"/></g>`,
    flower: `<g fill="#f28cb4"><circle cy="-7" r="5"/><circle cx="6.6" cy="-2" r="5"/><circle cx="4" cy="6" r="5"/><circle cx="-4" cy="6" r="5"/><circle cx="-6.6" cy="-2" r="5"/></g><circle r="3.5" fill="${Y}"/>`,
    blossom: `<g fill="#f6c1d0"><circle cy="-6" r="4.5"/><circle cx="5.7" cy="-1.8" r="4.5"/><circle cx="3.5" cy="5" r="4.5"/><circle cx="-3.5" cy="5" r="4.5"/><circle cx="-5.7" cy="-1.8" r="4.5"/></g><circle r="2.5" fill="#e91e63"/>`,
    tie: `<path d="M-4-13 H4 L2-8 L6 9 L0 14 L-6 9 L-2-8Z" fill="#4a7fdf"/><path d="M-3 0 L4 -3 M-4 5 L5 2" stroke="${W}" stroke-width="1.2"/>`,
    glasses: `<circle cx="-7" r="6" fill="none" stroke="${W}" stroke-width="2"/><circle cx="7" r="6" fill="none" stroke="${W}" stroke-width="2"/><path d="M-1 0 h2 M-13-1 L-16-4 M13-1 L16-4" stroke="${W}" stroke-width="2"/>`,
    sun: `<circle r="7" fill="${Y}"/><g stroke="${Y}" stroke-width="2" stroke-linecap="round"><path d="M0-14V-10M0 10V14M-14 0H-10M10 0H14M-10-10l3 3M7 7l3 3M10-10l-3 3M-7 7l-3 3"/></g>`,
    leaf: `<path d="M0 13 C-14 4 -10-10 0-14 C10-10 14 4 0 13Z" fill="#d9822b"/><path d="M0 13V-10" stroke="#a0522d" stroke-width="1.5"/>`,
    snowflake: `<g stroke="${W}" stroke-width="2" stroke-linecap="round"><path d="M0-13V13M-11-6.5L11 6.5M-11 6.5L11-6.5"/><path d="M-3-10 L0-7 L3-10 M-3 10 L0 7 L3 10"/></g>`,
    tricolor: `<path d="M-10-12V14" stroke="${W}" stroke-width="1.6"/><rect x="-9" y="-12" width="7" height="13" fill="#3c5aa6"/><rect x="-2" y="-12" width="7" height="13" fill="${W}"/><rect x="5" y="-12" width="7" height="13" fill="${R}"/>`,
    jollyroger: `<path d="M-10-12V14" stroke="${W}" stroke-width="1.6"/><rect x="-9" y="-12" width="22" height="15" fill="#111"/><circle cx="2" cy="-6" r="3.5" fill="${W}"/><path d="M-4 0 L8-2 M-4-2 L8 0" stroke="${W}" stroke-width="1.6"/>`,
    shofar: `<path d="M-13 6 C-6 10 6 6 10-8 L14-10 L12-4 C8 8 -4 14 -13 9Z" fill="#d7b98e" stroke="#a0522d" stroke-width="1"/>`,
    cat: `<path d="M-10 12 V-2 L-11-12 L-4-6 H4 L11-12 L10-2 V12Z" fill="#2c3e50" stroke="${W}" stroke-width="1"/><circle cx="-4" cy="1" r="1.6" fill="${Y}"/><circle cx="4" cy="1" r="1.6" fill="${Y}"/>`,
    diya: `<path d="M-13 2 C-10 12 10 12 13 2Z" fill="#e67e22"/><path d="M8 2 C10 0 12-1 14 0" stroke="#e67e22" stroke-width="2" fill="none"/><path d="M0-12 C4-6 3-1 0 1 C-3-1 -4-6 0-12Z" fill="${Y}"/>`,
    candle: `<rect x="-4" y="-4" width="8" height="16" rx="1" fill="${W}"/><path d="M0-14 C3-10 2-6 0-5 C-2-6 -3-10 0-14Z" fill="${Y}"/>`,
    nobag: `<path d="M-9-5 H9 L8 12 H-8Z" fill="none" stroke="${W}" stroke-width="2"/><path d="M-4-5 V-9 A4 4 0 0 1 4-9 V-5" fill="none" stroke="${W}" stroke-width="2"/><path d="M-13 13 L13-13" stroke="${R}" stroke-width="2.5"/>`,
    sweater: `<path d="M-6-12 L-14-6 L-11 2 L-8 0 V13 H8 V0 L11 2 L14-6 L6-12 C4-9 -4-9 -6-12Z" fill="${R}"/><path d="M-8 3 L-4 7 L0 3 L4 7 L8 3" stroke="${W}" stroke-width="1.5" fill="none"/><circle cx="0" cy="-4" r="1.5" fill="${G}"/>`,
    crescent: `<path d="M3-12 A12 12 0 1 0 3 12 A9 9 0 1 1 3-12Z" fill="${Y}"/><path d="M10-6 L11.2-2.8 L14.5-2.8 L11.8-0.8 L12.8 2.4 L10 0.5 L7.2 2.4 L8.2-0.8 L5.5-2.8 L8.8-2.8Z" fill="${Y}"/>`,
  };

  // ---------- render ----------
  const slug = name => String(name || '').toLowerCase().replace(/['’]/g, '').replace(/&/g, 'and').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  // For the holidays overview page (holidays.html).
  window.astoriaHolidays = { rangesFor, icons: () => ICONS, slug, iso, pacificToday };
  if (document.body && document.body.dataset.page === 'holidays') return;

  const params = new URLSearchParams(location.search);
  const forced = params.get('holiday');          // ?holiday=<name> previews one holiday on any day; ?holiday=off hides all
  if (forced === 'off') return;
  fetch('content/holidays.json', { cache: 'no-cache' }).then(r => r.ok ? r.json() : null).then(cfg => {
    if (!cfg || (cfg.enabled === false && !forced)) return;
    const today = params.get('date') && /^\d{4}-\d\d-\d\d$/.test(params.get('date')) ? params.get('date') : pacificToday();
    const year = +today.slice(0, 4);
    const list = (cfg.holidays || []).filter(h => h.name && (forced ? slug(h.name) === forced : h.show !== false))
      .filter(h => forced || [year - 1, year, year + 1].some(y => rangesFor(h, y).some(([s, e]) => iso(s) <= today && today <= iso(e))))
      .map((h, i) => ({ id: (h.extras && h.extras !== 'none' ? h.extras : 'h' + i), name: h.name, icon: h.icon, colors: (h.colors || []).filter(c => /^#?[0-9a-f]{3,8}$/i.test(String(c).trim())).map(c => (c.trim()[0] === '#' ? '' : '#') + c.trim()) }))
      .map(h => ({ ...h, colors: h.colors.length ? h.colors : null }));
    if (list.length) decorate(list);
  }).catch(() => {});

  function decorate(list) {

  // 1) String of lights: the colors of every festive holiday today, mixed together.
  const palettes = list.filter(h => h.colors).map(h => h.colors);
  const garland = document.getElementById('garland');
  if (garland && palettes.length) {
    const colors = []; const longest = Math.max(...palettes.map(p => p.length));
    for (let i = 0; i < longest * palettes.length; i++) { const p = palettes[i % palettes.length]; colors.push(p[Math.floor(i / palettes.length) % p.length]); }
    const spots = [[15, 15.5], [30, 19.5], [45, 15.5], [75, 15.5], [90, 19.5], [105, 15.5]];
    const bulbs = spots.map(([x, y], i) => `<ellipse cx='${x}' cy='${y}' rx='3' ry='4.2' fill='${colors[i % colors.length]}' stroke='rgba(0,0,0,.25)' stroke-width='.6'/>`).join('');
    const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='120' height='24'><path d='M0 3 Q30 15 60 3 Q90 15 120 3' fill='none' stroke='%23123' stroke-width='1.5'/><path d='M15 9v3M45 9v3M75 9v3M105 9v3M30 13v3M90 13v3' stroke='%23123'/>${bulbs.replace(/#/g, '%23')}</svg>`;
    garland.style.backgroundImage = `url("data:image/svg+xml,${svg}")`;
    garland.hidden = false;
  }

  // 2) One small icon per holiday in the skyline's sky.
  const layer = document.getElementById('holidayIcons');
  if (layer) {
    const slots = [[70, 50], [250, 42], [410, 38], [330, 66], [500, 58], [570, 32], [30, 92]];
    layer.innerHTML = list.slice(0, slots.length).map((h, i) => `<g transform="translate(${slots[i][0]} ${slots[i][1]}) scale(1.25)"><title>${h.name}</title>${ICONS[h.icon] || ICONS.star}</g>`).join('');
  }

  // 3) Christmas also gets snow, a wreath on the Column and lights on the bridge.
  list.forEach(h => document.body.classList.add('holiday-' + h.id));

  // 4) Only when previewing (?holiday=…): say which holiday is shown. Visitors see names by hovering the icons.
  const line = document.getElementById('holidayLine');
  if (line && forced) {
    const names = list.map(h => h.name);
    const joined = names.length < 3 ? names.join(' and ') : names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1];
    line.textContent = forced ? `Previewing decorations: ${joined}` : `Today's decorations: ${joined}`;
    line.hidden = false;
  }
  }
})();
