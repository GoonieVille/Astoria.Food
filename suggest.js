// Sends the "Suggest a place" form without leaving the page.
(() => {
  const $ = (id) => document.getElementById(id);
  const form = $('suggest');
  const button = form.querySelector('[type=submit]');
  const sorry = "Sorry, that didn't go through. Your answers are still here, so please try again in a minute. If your browser blocks scripts, allow goonievilleoregon.workers.dev first.";

  form.onsubmit = async (ev) => {
    ev.preventDefault();
    $('problem').textContent = '';
    button.disabled = true;
    try {
      const res = await fetch(form.action, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(Object.fromEntries(new FormData(form))),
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
