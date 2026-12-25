// Sends the "Suggest a place" form without leaving the page.
(() => {
  const $ = (id) => document.getElementById(id);
  const form = $('suggest');
  const button = form.querySelector('[type=submit]');
  const sorry = "Sorry, that didn't go through. Your answers are still here, so please try again in a minute. If your browser blocks scripts, allow goonievilleoregon.workers.dev first.";

  const opened = Date.now();

  // About the browser and device, for David's private record (see worker/README.md).
  // The note above the button tells visitors about it.
  async function details() {
    const hints = await navigator.userAgentData?.getHighEntropyValues?.(['model', 'platformVersion', 'fullVersionList']).catch(() => null);
    return {
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      languages: (navigator.languages || []).join(', '),
      screen: `${screen.width} x ${screen.height}`,
      window: `${innerWidth} x ${innerHeight}`,
      pixel_ratio: devicePixelRatio,
      touch_points: navigator.maxTouchPoints,
      color_scheme: matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light',
      came_from: document.referrer,
      seconds_on_page: Math.round((Date.now() - opened) / 1000),
      device_model: hints?.model,
      system_version: hints && `${hints.platform} ${hints.platformVersion}`,
      browser_versions: hints?.fullVersionList?.map((b) => `${b.brand} ${b.version}`).join(', '),
    };
  }

  form.onsubmit = async (ev) => {
    ev.preventDefault();
    $('problem').textContent = '';
    button.disabled = true;
    try {
      const res = await fetch(form.action, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...Object.fromEntries(new FormData(form)), details: await details().catch(() => ({})) }),
      });
      if (res.ok) {
        form.reset();
        form.hidden = true;
        $('thanks').hidden = false;
        $('thanks').focus();
      } else {
        $('problem').textContent = (await res.json()).error || sorry;
      }
    } catch {
      $('problem').textContent = sorry;
    }
    button.disabled = false;
    // Each spam check works once.
    window.turnstile?.reset();
  };
  $('another').onclick = () => { $('thanks').hidden = true; form.hidden = false; $('name').focus(); };
})();
