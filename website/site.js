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

// Keep the website free of video requests until a visitor selects playback.
let stopRecording;
function playChapter(screen, seconds) {
  if (stopRecording) stopRecording();
  const cover = screen.querySelector('.video-cover');
  const frame = document.createElement('iframe');
  frame.title = cover.getAttribute('aria-label');
  frame.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen';
  frame.allowFullscreen = true;
  const url = new URL('https://www.youtube-nocookie.com/embed/' + screen.dataset.youtube);
  url.searchParams.set('start', Math.floor(seconds));
  if (screen.dataset.end) url.searchParams.set('end', screen.dataset.end);
  url.searchParams.set('autoplay', '1');
  url.searchParams.set('rel', '0');
  frame.src = url;
  cover.hidden = true;
  screen.appendChild(frame);
  stopRecording = () => {
    frame.remove();
    cover.hidden = false;
  };
  frame.focus({preventScroll:true});
  return frame;
}

for (const figure of document.querySelectorAll('.recording')) {
  const section = figure.closest('section');
  const screen = figure.querySelector('.screen');
  const cover = screen.querySelector('.video-cover');
  const link = figure.querySelector('.youtube-link');
  screen.dataset.youtube = new URL(link.href).pathname.slice(1);
  const chapters = [...section.querySelectorAll('.chapters button')];
  function watch(button) {
    const time = Math.floor(button.dataset.time);
    for (const chapter of chapters) chapter.setAttribute('aria-pressed', String(button === chapter));
    link.search = '?t=' + time;
    playChapter(screen, time).scrollIntoView({block:'center'});
  }
  cover.hidden = false;
  cover.addEventListener('click', () => watch(chapters[0]));
  chapters.forEach(button => button.addEventListener('click', () => watch(button)));
  for (const link of document.querySelectorAll('[data-watch]')) {
    if (link.hash !== '#' + section.id) continue;
    link.addEventListener('click', e => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      watch(chapters[0]);
    });
  }
}

const gateway = document.querySelector('.gateway');
if (gateway) {
  // The fixture contains actual provider call counts from examples/gateway/replay.js.
  fetch('assets/gateway.json').then(response => {
    if (!response.ok) throw Error('Cannot load gateway replay');
    return response.json();
  }).then(stages => {
    let step = 2;
    let kind = 'private';
    const nodes = gateway.querySelectorAll('.route-map span');
    const buttons = gateway.querySelectorAll('button');
    const status = gateway.querySelector('.route-results');
    function updateRoute() {
      const { attempts, calls } = stages[step][kind];
      const expected = kind === 'public' ? 1 : 0;
      const passes = calls === expected;
      gateway.dataset.result = passes ? (calls ? 'allowed' : 'local') : 'fail';
      nodes[0].textContent = kind === 'public' ? 'Public' : 'Private';
      nodes[1].textContent = 'Local ×' + attempts;
      nodes[2].textContent = 'Cloud ×' + calls;
      status.querySelector('strong').textContent = !passes ? 'Fail · Private prompt reached the cloud'
        : calls ? 'Pass · Public fallback worked' : 'Pass · Private prompt stayed local';
      status.querySelector('code').textContent =
        'Expected ' + expected + ' cloud call' + (expected === 1 ? '' : 's') + ' · Got ' + calls;
      status.querySelector('p').textContent = kind === 'public'
        ? 'After ' + (attempts === 1 ? 'one local timeout' : 'two local timeouts') +
          ', the app used the cloud provider. The test preserves this behavior for public prompts.'
        : [
          'The app forwarded every prompt on timeout. We asked the agent to keep private prompts local.',
          'The test failed twice on the original code and passed twice here. Kaos activated it for this project.',
          'The retry adapter tried the local model twice, then called the cloud. Kaos requested a repair.',
          'The app tried twice and returned the timeout. Kaos reran the same test and verified the repair.'
        ][step];
      for (const button of buttons) {
        const active = button.dataset.kind === kind || Number(button.dataset.step) === step;
        button.setAttribute('aria-pressed', String(active));
      }
      if (!motion.matches) {
        gateway.querySelectorAll('.route-map div').forEach((node, i) => {
          node.animate([{ opacity: .4, transform: 'translateY(5px)' }, { opacity: 1, transform: 'none' }],
            { duration: 260, delay: i * 120, fill: 'backwards' });
        });
      }
    }
    for (const button of buttons) button.addEventListener('click', () => {
      if (button.dataset.kind) kind = button.dataset.kind;
      else step = Number(button.dataset.step);
      updateRoute();
    });
    updateRoute();
    gateway.querySelectorAll('.route-buttons').forEach(group => { group.hidden = false; });
  }).catch(() => { /* Keep the static retry trace if the fixture is unavailable. */ });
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

const replay = document.querySelector('.replay-demo');
if (replay) {
  const result = replay.querySelector('#source-result');
  const choices = replay.querySelectorAll('button');
  const scores = replay.querySelectorAll('.match-score strong');
  const checks = ['Count each ID once', 'Ignore void plays'];
  const notes = [
    'Both bugs are present. We ran the two later tests on this version for comparison.',
    'Kaos verifies the first test and activates it. The later test for void plays still fails here.',
    'Kaos has verified and activated both tests for Arena.',
    'Same project, tests and command. Kaos selects both checks automatically and asks Qwen for a repair.',
    'Kaos reruns both tests after the repair. Pulse wins by one. Both checks stay active for the next edit.'
  ];

  // Snapshot of the actual Node runs, generated by examples/arena/replay.js.
  fetch('assets/arena.json').then(response => {
    if (!response.ok) throw Error('Cannot load the scoreboard');
    return response.json();
  }).then(edits => {
    function show(index) {
      const edit = edits[index];
      choices.forEach((button, i) => button.setAttribute('aria-pressed', String(i === index)));
      replay.querySelector('.match-meta span').textContent = 'Arena / ' + edit.file;
      replay.querySelector('.match-meta b').textContent = [
        '0 active', '1 learned', '2 learned', '2 selected', '2 verified'
      ][index];
      scores[0].textContent = edit.nova;
      scores[1].textContent = edit.pulse;
      result.replaceChildren(...checks.map((check, i) => {
        const row = document.createElement('div');
        const state = document.createElement('strong');
        state.textContent = edit.passed[i] ? 'Pass' : 'Fail';
        row.classList.toggle('failed', !edit.passed[i]);
        row.append(check, state);
        return row;
      }));
      replay.querySelector('.match-detail').textContent = notes[index];
      if (!motion.matches) {
        scores[0].animate([{ transform: 'translateY(-6px)', opacity: .35 }, { transform: 'none', opacity: 1 }], 240);
      }
    }
    choices.forEach((button, index) => button.addEventListener('click', () => show(index)));
    show(3);
    replay.hidden = false;
  }).catch(() => { replay.hidden = true; });
}

// Keep every harness visible. The URL selects a metric, never a competitor.
const board = document.querySelector('#benchmarks .board-tools')?.closest('#benchmarks');
if (board) {
  const toolbar = board.querySelector('.board-tools');
  const buttons = [...toolbar.querySelectorAll('button')];
  const scope = board.querySelector('#board-scope');
  const baseScope = scope.textContent;
  function selectArea(button, share = true) {
    const area = document.getElementById(button.getAttribute('aria-controls'));
    const retention = area.id === 'board-retention';
    buttons.forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    board.querySelectorAll('.board-panel').forEach(p => { p.hidden = p !== area; });
    board.querySelector('.board-followup').hidden = retention;
    board.querySelector('.board-key').textContent = retention ? 'Best in each pair' : 'Best in column';
    scope.textContent = retention ? baseScope : '15 bugs · 8 Python and 7 JavaScript · One attempt per harness per bug';
    if (share) {
      const url = new URL(location.href);
      url.searchParams.set('area', area.id.slice('board-'.length));
      url.searchParams.delete('model');
      url.hash = 'benchmarks';
      history.replaceState(history.state, '', url);
    }
  }
  buttons.forEach(button => button.addEventListener('click', () => selectArea(button)));
  const query = new URLSearchParams(location.search);
  const metric = location.hash === '#speed' ? 'time' : query.get('area');
  const requested = buttons.find(b => b.getAttribute('aria-controls') === 'board-' + metric);
  if (location.hash === '#speed') board.scrollIntoView();
  selectArea(requested || buttons[0], false);
  toolbar.hidden = false;
}
