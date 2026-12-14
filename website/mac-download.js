// All signals stay in this page. Never use "Intel Mac OS X" or MacIntel as
// CPU evidence. Both are common on Apple silicon. Leave both links usable.
async function macInstaller(nav, renderer) {
  const hints = nav.userAgentData;
  const mac = hints?.platform ? hints.platform === 'macOS' :
    /^Mac/.test(nav.platform || '') || /Macintosh/.test(nav.userAgent || '');
  if (!mac || hints?.mobile || nav.maxTouchPoints > 1 ||
      /iPad|iPhone|iPod|Android/.test(nav.userAgent || '')) return null;

  let cpu = '';
  try {
    const result = await hints?.getHighEntropyValues?.(['architecture']);
    cpu = result?.architecture?.toLowerCase() || '';
  } catch { /* Some browsers restrict high-entropy client hints. */ }
  if (/^(arm|arm64|aarch64)$/.test(cpu)) return 'arm64';

  // An Intel browser running through Rosetta can report x86 on an M-series Mac.
  // Prefer explicit evidence of Apple hardware when available.
  let graphics = '';
  try { graphics = renderer() || ''; } catch { /* Leave the manual choice available. */ }
  if (/\bApple (?:M\d+|GPU)\b/i.test(graphics)) return 'arm64';
  if (/^(x86|x86_64|x64)$/.test(cpu) ||
      /\bIntel(?:\(R\))? (?:Iris|HD|UHD)|\b(?:AMD |ATI )?Radeon\b/i.test(graphics)) return 'x86_64';
  return null;
}

function graphicsName() {
  const context = document.createElement('canvas').getContext('webgl');
  if (!context) return '';
  try {
    const ext = context.getExtension('WEBGL_debug_renderer_info');
    return ext ? context.getParameter(ext.UNMASKED_RENDERER_WEBGL) : '';
  } finally {
    context.getExtension('WEBGL_lose_context')?.loseContext();
  }
}

async function recommendMac(card) {
  // Do not move a link under a pointer or keyboard focus.
  let locked = false;
  for (const event of ['focusin', 'pointerdown', 'pointermove']) {
    card.addEventListener(event, () => { locked = true; }, {once:true});
  }
  const arch = await Promise.race([
    macInstaller(navigator, graphicsName),
    new Promise(resolve => setTimeout(() => resolve(null), 1200))
  ]);
  if (!arch || locked) return;
  const choice = card.querySelector('[data-chip="' + arch + '"]');
  const name = arch === 'arm64' ? 'Apple silicon' : 'Intel';
  choice.parentElement.prepend(choice);
  choice.classList.remove('ghost');
  choice.classList.add('preferred');
  card.classList.add('mac-match');
  card.querySelector('[data-mac-status]').textContent = 'Recommended for this Mac';
  card.querySelector('[data-mac-guide]').textContent =
    'This Mac appears to use ' + name + '. Both downloads are signed and notarized. Installing for someone else? Choose the installer for their Mac.';
}

if (typeof document !== 'undefined') {
  const card = document.querySelector('[data-mac-installer]');
  if (card) recommendMac(card).catch(() => {});
}
