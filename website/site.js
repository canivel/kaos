const menu = document.querySelector('.menu');
const header = document.querySelector('header');

function setMenu(open) {
  menu.setAttribute('aria-expanded', String(open));
  header.classList.toggle('open', open);
}
menu.addEventListener('click', e => {
  const open = !header.classList.contains('open');
  setMenu(open);
  if (open && e.detail === 0) header.querySelector('nav a').focus();
});
header.addEventListener('focusout', e => {
  if (!header.contains(e.relatedTarget)) setMenu(false);
});
document.addEventListener('click', e => {
  if (!menu.contains(e.target)) setMenu(false);
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && header.classList.contains('open')) {
    setMenu(false);
    menu.focus();
  }
});

const motion = matchMedia('(prefers-reduced-motion: reduce)');
if (!motion.matches && 'IntersectionObserver' in window) {
  const observer = new IntersectionObserver(entries => {
    for (const { target, isIntersecting } of entries) {
      if (isIntersecting) {
        target.classList.remove('waiting');
        observer.unobserve(target);
      }
    }
  });
  document.querySelectorAll('.reveal').forEach(section => {
    section.classList.add('waiting');
    observer.observe(section);
  });
}

const video = document.querySelector('.recording video');
if (video) {
  const chapters = [...document.querySelectorAll('.chapters button')];
  function selectFormat() {
    if (!video.currentSrc) return;
    const portrait = video.currentSrc.endsWith('two-apps-mobile.mp4');
    video.poster = portrait ? 'assets/two-apps-mobile.jpg' : 'assets/two-apps.jpg';
    video.width = portrait ? 1080 : 1920;
    video.height = portrait ? 1350 : 1080;
    document.querySelector('#recording-details a[download]').href = video.currentSrc;
  }
  video.addEventListener('loadedmetadata', selectFormat);
  selectFormat();
  function watch(time) {
    video.currentTime = time;
    video.play().catch(() => { /* Native controls remain available. */ });
  }
  chapters.forEach(button => button.addEventListener('click', () => watch(+button.dataset.time)));
  document.querySelectorAll('[data-watch]').forEach(link => link.addEventListener('click', e => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    video.scrollIntoView({ block: 'center' });
    video.focus({ preventScroll: true });
    watch(0);
  }));
  video.addEventListener('timeupdate', () => {
    const active = chapters.filter(b => +b.dataset.time <= video.currentTime).pop();
    for (const b of chapters) b.setAttribute('aria-pressed', String(b === active));
  });
}

const example = document.querySelector('.directory');
if (example) {
  const versions = example.querySelector('.versions');
  const rows = [...example.querySelectorAll('tbody tr')];
  let fixed = false;
  function renderExport() {
    const exported = [];
    const errors = [];
    for (const row of rows) {
      const name = row.cells[0].textContent;
      const button = row.querySelector('button');
      const archived = button.getAttribute('aria-pressed') === 'true';
      const include = !fixed || !archived;
      button.textContent = archived ? 'Archived' : 'Active';
      button.setAttribute('aria-label', button.textContent + ' · Change account status for ' + name);
      row.cells[2].textContent = include ? 'Yes' : 'No';
      row.classList.toggle('failed', archived && include);
      if (include) exported.push(name);
      if (archived && include) errors.push(name);
    }
    const issue = errors.length ? 'Archived accounts included (' + errors.join(', ') + ').'
      : 'No archived accounts included.';
    example.querySelector('[role=status]').textContent =
      (exported.length ? 'CSV rows · ' + exported.join(' · ') : 'No CSV rows') + '. ' + issue;
  }
  for (const row of rows) {
    const button = document.createElement('button');
    button.setAttribute('aria-pressed', String(row.cells[1].textContent === 'Archived'));
    button.addEventListener('click', () => {
      button.setAttribute('aria-pressed', String(button.getAttribute('aria-pressed') !== 'true'));
      renderExport();
    });
    row.cells[1].replaceChildren(button);
  }
  for (const button of versions.children) button.addEventListener('click', () => {
    for (const item of versions.children) item.setAttribute('aria-pressed', String(button === item));
    fixed = button.dataset.rule === 'after';
    renderExport();
  });
  versions.hidden = false;
  renderExport();
}

document.querySelectorAll('.copy').forEach(button => {
  let timeout;
  button.addEventListener('click', async () => {
    const code = button.closest('.command').querySelector('code');
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = 'Copied';
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent = 'Selected';
    }
    clearTimeout(timeout);
    timeout = setTimeout(() => { button.textContent = 'Copy'; }, 2000);
  });
});

const settingsDemo = document.querySelector('.settings-demo');
if (settingsDemo) {
  const fields = [['days', '7', '30'], ['drafts', 'false', 'true']];
  const buttons = [...settingsDemo.querySelectorAll('button')];
  const status = settingsDemo.querySelector('[role=status]');
  function updateSettings() {
    const issues = [];
    buttons.forEach((button, i) => {
      const [key, expected] = fields[i];
      const value = button.textContent;
      const failed = value !== expected;
      button.setAttribute('aria-label', value + ' · Change ' + key);
      button.classList.toggle('failed', failed);
      if (failed) issues.push(key + ' must equal ' + expected);
    });
    status.textContent = issues.length ? 'Failed · ' + issues.join(' · ') : 'Both settings match the correction.';
    status.classList.toggle('failed', issues.length > 0);
  }
  buttons.forEach((button, i) => {
    button.disabled = false;
    button.addEventListener('click', () => {
      const [, expected, other] = fields[i];
      button.textContent = button.textContent === expected ? other : expected;
      updateSettings();
    });
  });
  updateSettings();
}

if (video) {
  const bar = document.querySelector('.transport');
  const speed = bar.querySelector('.speed');
  const cc = bar.querySelector('.subtitles');
  const captions = video.querySelector('track').track;
  const speeds = [1, 1.25, 1.5, 2, 0.75];
  function move(amount) {
    video.currentTime = Math.max(0, Math.min(video.duration || 64, video.currentTime + amount));
  }
  bar.querySelectorAll('[data-move]').forEach(button => {
    button.addEventListener('click', () => {
      if (button.dataset.move === 'chapter') {
        document.querySelector('.chapters [aria-pressed=true]').click();
      } else move(Number(button.dataset.move));
    });
  });
  speed.addEventListener('click', () => {
    video.playbackRate = speeds[(speeds.indexOf(video.playbackRate) + 1) % speeds.length];
  });
  video.addEventListener('ratechange', () => {
    speed.textContent = video.playbackRate + '×';
    speed.setAttribute('aria-label', video.playbackRate + '× playback speed');
  });
  cc.addEventListener('click', () => {
    const show = captions.mode !== 'showing';
    for (const track of video.textTracks) track.mode = 'disabled';
    captions.mode = show ? 'showing' : 'disabled';
  });
  video.textTracks.addEventListener('change', () => {
    cc.setAttribute('aria-pressed', String([...video.textTracks].some(track => track.mode === 'showing')));
  });
  bar.hidden = false;
}

const replay = document.querySelector('.replay-demo');
if (replay) {
  const source = replay.querySelector('textarea');
  const result = replay.querySelector('[role=status]');
  const choices = replay.querySelectorAll('button');
  const domains = ['fonts.googleapis.com', 'fonts.gstatic.com'];

  // Literal.violations in kaos/harness/checks.py reports the first matching line.
  function checkSource() {
    const lines = source.value.split(/\r\n?|[\n\v\f\x1c-\x1e\x85\u2028\u2029]/);
    result.replaceChildren(...domains.map(domain => {
      const n = lines.findIndex(line => line.includes(domain));
      const row = document.createElement('div');
      const state = document.createElement(n < 0 ? 'strong' : 'button');
      row.classList.toggle('failed', n >= 0);
      state.textContent = n < 0 ? 'Pass' : 'Fail · L' + (n + 1);
      if (n >= 0) {
        state.setAttribute('aria-label', state.textContent + ' · Select ' + domain);
        state.addEventListener('click', () => {
          const start = source.value.indexOf(domain);
          source.focus({ preventScroll: true });
          source.setSelectionRange(start, start + domain.length);
          source.scrollIntoView({ block: 'nearest' });
        });
      }
      row.append(domain, state);
      return row;
    }));
  }

  fetch('assets/invoice-drafts.json').then(response => {
    if (!response.ok) throw Error('Cannot load the recorded drafts');
    return response.json();
  }).then(drafts => {
    function load(index) {
      source.value = drafts[index];
      // Start just above the first font link, with the surrounding HTML visible.
      source.scrollTop = index ? 0 : parseFloat(getComputedStyle(source).lineHeight) * 5;
      source.scrollLeft = 0;
      choices.forEach((b, i) => b.setAttribute('aria-pressed', String(i === index)));
      checkSource();
    }
    choices.forEach((button, index) => button.addEventListener('click', () => load(index)));
    source.addEventListener('input', () => {
      choices.forEach(b => b.setAttribute('aria-pressed', 'false'));
      checkSource();
    });
    replay.hidden = false;
    load(0);
  }).catch(() => { replay.hidden = true; });
}
