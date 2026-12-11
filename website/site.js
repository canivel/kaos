// Names the visitor's system on the download buttons. Nothing is sent anywhere.
(function () {
  var ua = navigator.userAgent || '', p = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '';
  var base = 'https://github.com/canivel/kaos/releases/latest/download/';
  var os = /Win/i.test(p) || /Windows/i.test(ua) ? 'win'
    : /Mac/i.test(p) || /Macintosh/i.test(ua) ? 'mac'
    : /Linux/i.test(p) && !/Android/i.test(ua) ? 'linux' : '';
  if (/iPhone|iPad|Android/i.test(ua)) os = '';
  var names = { mac: 'macOS', win: 'Windows', linux: 'Linux' };
  var files = { mac: 'KAOS-macos-arm64.dmg', win: 'KAOS-Setup.exe', linux: 'kaos-linux-x86_64' };
  if (!os) return;
  document.querySelectorAll('.btn.big[data-download]').forEach(function (a) {
    a.textContent = 'Download for ' + names[os];
  });
  var primary = document.getElementById('primary');
  if (primary) {
    primary.href = base + files[os];
    primary.textContent = 'Download for ' + names[os];
    var note = document.getElementById('primary-note');
    if (note) note.textContent = os === 'mac'
      ? 'Apple silicon. On an Intel Mac, use the Intel .dmg below.' : files[os] + ', from GitHub Releases.';
  }
  var card = document.querySelector('[data-os="' + os + '"]');
  if (card) card.style.borderColor = 'var(--accent)';
})();
