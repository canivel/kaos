'use strict';
const updates = (() => {
  const dialog = $('update-dialog');
  const status = $('update-status');
  const toggle = $('update-auto');
  const check = $('update-check');
  const install = $('update-install');
  const link = $('update-link');
  const badges = [...document.querySelectorAll('.update-badge')];
  let timer, current;
  function render(data) {
    current = data;
    const {phase, latest, size, automatic, packaged} = data;
    const busy = ['checking','downloading'].includes(phase);
    const label = latest ? 'Kaos ' + latest : 'Kaos';
    const amount = size ? (size / 1048576).toFixed(1) + ' MB' : '';
    const messages = {
      idle: packaged ? 'Kaos checks GitHub for stable releases every six hours.' : 'This copy is managed outside the desktop installer.',
      checking: 'Checking GitHub for a stable release…',
      current: 'You’re up to date.',
      available: label + ' is available. The signed update is ' + amount + '.',
      downloading: 'Downloading and verifying ' + label + ' · ' + amount,
      ready: label + ' is ready. Quit and reopen Kaos to use it. Your current sessions can finish first.',
      reverted: label + ' didn’t finish starting. Kaos kept your previous version.',
      installer: label + (packaged ? ' needs a new installer.' : ' is available. Use your package manager or download the desktop app.'),
      error: 'Kaos couldn’t check or verify the update. Try again or open GitHub Releases.'
    };
    status.textContent = messages[phase];
    toggle.checked = automatic;
    $('update-preference').hidden = !packaged;
    $('update-version').textContent = 'Installed · Kaos ' + data.current;
    $('update-time').textContent = data.checked ? 'Last checked ' + new Date(data.checked * 1000).toLocaleString() : '';
    install.hidden = !['available','reverted'].includes(phase);
    check.disabled = busy;
    link.href = 'https://github.com/canivel/kaos/releases/' + (latest ? 'tag/desktop-v' + latest : 'latest');
    link.textContent = phase === 'installer' ? 'Get the installer ↗' : 'Release notes ↗';
    for (const badge of badges) {
      badge.hidden = !latest;
      badge.textContent = phase === 'ready' ? 'Update ready' : 'Update available';
      badge.title = label;
    }
    clearTimeout(timer);
    if (packaged || busy) timer = setTimeout(() => refresh(), busy ? 800 : 30000);
  }
  async function refresh(action) {
    clearTimeout(timer);
    try { render(await api('updates', action ? {action} : undefined)); }
    catch (e) { status.textContent = e.message; check.disabled = false; }
  }
  function open() {
    $('update-report').replaceChildren(reportBug());
    if (!dialog.open) dialog.showModal();
    refresh();
  }
  function init() {
    for (const badge of badges) badge.onclick = open;
    $('update-close').onclick = () => dialog.close();
    $('update-simple').onclick = open;
    check.onclick = () => refresh('check');
    install.onclick = () => refresh('install');
    toggle.onchange = async () => {
      toggle.disabled = true;
      try {
        S.prefs = await api('prefs', {auto_update:toggle.checked});
        await refresh();
      } catch (e) {
        toggle.checked = current.automatic;
        status.textContent = e.message;
      } finally { toggle.disabled = false; }
    };
    refresh('confirm');
    setTimeout(() => refresh(), 11000);
  }
  return {init,open};
})();
