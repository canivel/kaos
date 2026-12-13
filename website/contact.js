const form = document.querySelector('#contact-form');
const feedback = form.querySelector('[role="status"]');
const submit = form.querySelector('button');
form.hidden = false;

form.addEventListener('submit', async event => {
  event.preventDefault();
  if (submit.disabled) return;
  const fields = Object.fromEntries(new FormData(form));
  if (!fields.message.trim()) {
    feedback.textContent = 'Please enter a message.';
    form.elements.message.focus();
    return;
  }
  submit.disabled = true;
  feedback.textContent = 'Sending…';
  const cancellation = new AbortController();
  const timeout = setTimeout(() => cancellation.abort(), 25000);
  try {
    const response = await fetch('/api/contact', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(fields), signal: cancellation.signal
    });
    if (response.ok && (await response.json()).ok === true) {
      feedback.textContent = 'Message sent to KAOS support.';
      if (form.elements.email.value === fields.email && form.elements.message.value === fields.message) form.reset();
    } else if (response.status === 429) {
      feedback.textContent = 'Please wait a minute before sending another message.';
    } else if (response.status === 400) {
      feedback.textContent = 'Check your email address and message, then try again.';
    } else {
      throw new Error('Delivery unconfirmed');
    }
  } catch {
    feedback.textContent = 'We couldn’t confirm delivery. Your message is still here. Try again or email support@kaosharness.com.';
  } finally {
    clearTimeout(timeout);
    submit.disabled = false;
  }
});
