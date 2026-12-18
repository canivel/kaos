const nodemailer = require('nodemailer');

const recipients = new Map([['support', 'support@kaosharness.com'], ['contact', 'contact@kaosharness.com']]);
const sender = 'website@kaosharness.com';
const origins = new Set(['https://www.kaosharness.com', 'https://kaosharness.com', 'https://kaos-harness.vercel.app']);
const emailPattern = /^[a-z0-9_'%+-]+(?:\.[a-z0-9_'%+-]+)*@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/i;

// Limit bursts within each warm instance. No message contents or addresses are logged.
const attempts = new Map();
function allow(ip) {
  const now = Date.now();
  for (const [key, item] of attempts) {
    if (item.expires <= now) attempts.delete(key);
  }
  if (!attempts.has(ip)) {
    if (attempts.size >= 2048) return false;
    attempts.set(ip, { expires: now + 60000, count: 0 });
  }
  return ++attempts.get(ip).count <= 3;
}

module.exports = async function contact(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  const reply = status => res.status(status).json({ ok: status === 200 });
  if (req.method !== 'POST') {
    res.setHeader('Allow', 'POST');
    return reply(405);
  }
  const origin = req.headers.origin;
  if (!origins.has(origin) && !(process.env.VERCEL_URL && origin === 'https://' + process.env.VERCEL_URL)) {
    return reply(403);
  }
  if (!/^application\/json(?:;|$)/i.test(req.headers['content-type'] || '')) return reply(415);
  if (Number(req.headers['content-length']) > 32768) return reply(413);
  let body;
  try {
    body = typeof req.body === 'string' ? JSON.parse(req.body) : req.body;
  } catch {
    return reply(400);
  }
  if (!body || typeof body.email !== 'string' || typeof body.message !== 'string') return reply(400);
  if (body.company) return reply(400);
  const recipient = recipients.get(body.topic);
  if (!recipient) return reply(400);
  const email = body.email.trim();
  const message = body.message.trim();
  if (email.length > 254 || !emailPattern.test(email) || /[\r\n]/.test(body.email) ||
      !message || message.length > 4000 || message.includes('\0')) return reply(400);
  const password = process.env.KAOS_SMTP_PASSWORD;
  if (!password) return reply(503);
  if (!allow(req.headers['x-vercel-forwarded-for'] || req.socket?.remoteAddress || 'unknown')) {
    res.setHeader('Retry-After', '60');
    return reply(429);
  }
  const smtp = nodemailer.createTransport({
    host: 'smtp.purelymail.com', port: 465, secure: true,
    auth: { user: sender, pass: password },
    connectionTimeout: 6000, greetingTimeout: 5000, socketTimeout: 10000,
    disableFileAccess: true, disableUrlAccess: true
  });
  try {
    const result = await smtp.sendMail({
      from: { name: 'Kaos website', address: sender },
      to: recipient,
      replyTo: { address: email },
      subject: body.topic === 'support' ? 'Kaos support request' : 'Kaos website inquiry',
      text: 'Reply to ' + email + '\n\n' + message
    });
    if (!result.accepted.includes(recipient)) return reply(502);
    return reply(200);
  } catch {
    return reply(502);
  } finally {
    smtp.close();
  }
};
