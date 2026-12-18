(() => {
  const form = document.querySelector('#contact-form');
  const field = id => document.getElementById(id);
  const message = field('message'), status = field('status'), submit = field('submit');
  function route() {
    const topic = form.elements.topic.value;
    const address = topic + '@kaosharness.com';
    field('mail').textContent = address;
    field('mail').href = 'mailto:' + address;
    field('route').textContent = topic;
    message.placeholder = topic === 'support'
      ? 'What happened? Include your Kaos version and operating system.'
      : 'What would you like to discuss?';
    status.textContent = '';
  }
  function count() {
    field('count').textContent = message.value.length + ' / 4000';
    message.setCustomValidity(message.value.trim() ? '' : 'Enter a message.');
  }
  for (const radio of form.elements.topic) radio.addEventListener('change', route);
  message.addEventListener('input', count);
  field('again').onclick = () => {
    form.hidden = false;
    field('again').hidden = true;
    route();
    count();
    field('email').focus();
  };
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled) return;
    const body = JSON.stringify(Object.fromEntries(new FormData(form)));
    const address = field('mail').textContent;
    for (const input of form.elements) input.disabled = true;
    status.textContent = 'Sending…';
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 24000);
    try {
      const result = await fetch('/api/contact', {
        method:'POST', body, headers:{'Content-Type':'application/json'}, signal:controller.signal
      });
      if (result.status === 429) {
        status.textContent = 'Please wait a minute before sending again.';
      } else if (result.status === 400) {
        status.textContent = 'Check your reply address and message, then try again.';
      } else if (result.ok && (await result.json()).ok === true) {
        form.reset();
        form.hidden = true;
        status.textContent = '✓ Message sent to ' + address + '. We’ll reply by email.';
        field('again').hidden = false;
      } else throw new Error();
    } catch {
      status.textContent = 'We couldn’t confirm delivery. Your draft is still here. You can email ' + address + ' directly.';
    } finally {
      clearTimeout(timeout);
      for (const input of form.elements) input.disabled = false;
      status.focus();
    }
  });
  route();
  count();
  submit.disabled = false;
})();
