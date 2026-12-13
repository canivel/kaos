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

const youtubeIds = {
  arena: 'KfhjTX3Y_Ws',
  team: 'sM1pOnIu4K8',
  agents: 'jOm61-NxBro'
};
let stopRecording;
const recordings = document.querySelectorAll('.recording video');
for (const video of recordings) {
  const section = video.closest('section');
  const figure = video.closest('figure');
  const cover = figure.querySelector('.video-cover');
  const source = figure.querySelector('.video-source');
  const id = youtubeIds[figure.dataset.demo];
  const chapters = [...section.querySelectorAll('.chapters button')];
  const bar = section.querySelector('.transport');
  let useYouTube = Boolean(id);
  let start = 0;
  let frame;

  function highlight(time) {
    const current = chapters.filter(b => +b.dataset.time <= time).pop();
    for (const b of chapters) b.setAttribute('aria-pressed', String(b === current));
  }
  function stop() {
    video.pause();
    if (frame) {
      frame.remove();
      frame = null;
      cover.hidden = false;
    }
  }
  function select() {
    if (stopRecording !== stop) stopRecording?.();
    stopRecording = stop;
  }
  function switchSource() {
    video.hidden = useYouTube;
    bar.hidden = useYouTube;
    cover.hidden = !useYouTube;
    source.hidden = !id;
    source.textContent = useYouTube ? 'Use the local player' : 'Use YouTube';
  }
  function watch(time) {
    select();
    start = time;
    highlight(start);
    if (!useYouTube) {
      video.currentTime = start;
      video.play().catch(() => { /* Native controls remain available. */ });
      return video;
    }
    // The embed stays isolated in its own frame. No third-party script runs on this page.
    if (!frame) {
      frame = document.createElement('iframe');
      frame.title = video.getAttribute('aria-label');
      frame.referrerPolicy = 'strict-origin-when-cross-origin';
      frame.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen';
      frame.allowFullscreen = true;
      cover.hidden = true;
      cover.after(frame);
    }
    const url = new URL('https://www.youtube-nocookie.com/embed/' + id);
    url.search = new URLSearchParams({ autoplay: 1, playsinline: 1, start: Math.floor(start), rel: 0 });
    frame.src = url;
    return frame;
  }
  switchSource();
  video.addEventListener('play', select);
  video.addEventListener('timeupdate', () => {
    if (!useYouTube) highlight(video.currentTime);
  });
  cover.addEventListener('click', () => watch(start).focus({ preventScroll: true }));
  source.addEventListener('click', () => {
    if (!useYouTube) start = video.currentTime;
    stop();
    useYouTube = !useYouTube;
    switchSource();
    watch(start).focus({ preventScroll: true });
  });
  function selectFormat() {
    const portrait = video.querySelector('source[media]') && matchMedia('(max-width: 640px)').matches;
    const file = 'assets/' + figure.dataset.demo + (portrait ? '-mobile' : '');
    video.poster = file + '.jpg';
    video.width = portrait ? 1080 : 1920;
    video.height = portrait ? 1350 : 1080;
    section.querySelector('a[download]').href = file + '.mp4';
  }
  selectFormat();
  chapters.forEach(button => button.addEventListener('click', () => watch(+button.dataset.time)));
  document.querySelectorAll(`[data-watch][href="#${section.id}"]`).forEach(link => link.addEventListener('click', e => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    const player = watch(0);
    player.scrollIntoView({ block: 'center' });
    player.focus({ preventScroll: true });
  }));
  const speed = bar.querySelector('.speed');
  const cc = bar.querySelector('.subtitles');
  const captions = video.querySelector('track').track;
  const speeds = [1, 0.85, 0.75, 1.25, 1.5, 2];
  function move(amount) {
    video.currentTime = Math.max(0, Math.min(video.duration || Infinity, video.currentTime + amount));
  }
  bar.querySelectorAll('[data-move]').forEach(button => {
    button.addEventListener('click', () => {
      if (button.dataset.move === 'chapter') {
        section.querySelector('.chapters [aria-pressed=true]').click();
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

for (const chart of document.querySelectorAll('.bench-chart')) {
  const choices = chart.querySelector('.bench-choices');
  const buttons = [...choices.querySelectorAll('button')];
  const trials = [...chart.querySelectorAll('.bench-trial')];
  const values = trials.map(row => row.dataset.seconds.split(' ').map(Number));
  function selectTrial(index) {
    const times = values.map(row => row[index]);
    const max = Math.max(...times);
    buttons.forEach((button, i) => button.setAttribute('aria-pressed', String(i === index)));
    trials.forEach((trial, i) => {
      trial.querySelector('output').textContent = times[i].toFixed(2) + ' s';
      trial.style.setProperty('--fraction', times[i] / max);
    });
    chart.querySelector('.bench-caption').textContent = buttons[index].dataset.caption;
  }
  buttons.forEach((button, i) => button.addEventListener('click', () => selectTrial(i)));
  choices.hidden = false;
  selectTrial(0);
}

// The tables and evidence links also work without JavaScript.
const board = document.querySelector('#benchmarks');
if (board) {
  const toolbar = board.querySelector('.board-tools');
  const filter = toolbar.querySelector('select');
  const buttons = [...toolbar.querySelectorAll('button')];
  const scope = board.querySelector('#board-scope');
  const baseScope = scope.textContent;
  function selectArea(button, share = true) {
    const area = document.getElementById(button.getAttribute('aria-controls'));
    const terminal = ['board-time', 'board-cost'].includes(area.id);
    buttons.forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    board.querySelectorAll('.board-panel').forEach(p => { p.hidden = p !== area; });
    filter.parentElement.hidden = terminal;
    area.querySelectorAll('tbody').forEach(body => {
      body.hidden = !terminal && body.dataset.model !== filter.value;
    });
    if (!terminal) {
      area.querySelector('.board-note a').href = 'retention.html#' + filter.value;
      if (area.id === 'board-retention') {
        const rows = area.querySelectorAll('tbody:not([hidden]) tr[data-values]');
        const scores = [...rows].map(row => {
          const [hits, total] = row.querySelector('.metric small').textContent.split('/');
          const name = row.querySelector('img').alt || row.querySelector('th').textContent.trim();
          return name + ' fixed ' + hits + ' of ' + total + '.';
        });
        area.querySelector('#recovery-summary').textContent = scores.join(' ');
      }
    }
    if (share) {
      const url = new URL(location.href);
      url.searchParams.set('area', area.id.slice('board-'.length));
      if (terminal) url.searchParams.delete('model');
      else url.searchParams.set('model', filter.value);
      url.hash = 'benchmarks';
      history.replaceState(history.state, '', url);
    }
    scope.textContent = terminal
      ? 'Three Terminal-Bench 2 tasks. Kaos 3.3.0 used sample checks with memory off.'
      : baseScope;
  }
  for (const panel of board.querySelectorAll('.board-panel')) {
    const table = panel.querySelector('table');
    const headers = [...table.querySelectorAll('thead th')].slice(2);
    const preferred = headers[0].getAttribute('aria-sort');
    headers.forEach((header, index) => {
      const sort = document.createElement('button');
      sort.textContent = header.textContent;
      sort.title = 'Sort within each model';
      header.replaceChildren(sort);
      sort.addEventListener('click', () => {
        const direction = header.getAttribute('aria-sort') === preferred
          ? (preferred === 'ascending' ? 'descending' : 'ascending') : preferred;
        headers.forEach(h => h.removeAttribute('aria-sort'));
        header.setAttribute('aria-sort', direction);
        for (const body of table.tBodies) {
          const rows = [...body.querySelectorAll('[data-values]')];
          const score = row => Number(row.dataset.values.split(' ')[index]);
          rows.sort((a,b) => (score(a) - score(b)) * (direction === 'ascending' ? 1 : -1));
          for (const row of rows) {
            const toggle = row.querySelector('[aria-controls]');
            body.append(row);
            if (toggle) body.append(document.getElementById(toggle.getAttribute('aria-controls')));
          }
        }
      });
    });
    for (const link of table.querySelectorAll('[data-runs]')) {
      const detail = document.getElementById(link.dataset.runs);
      const row = link.closest('tr');
      const toggle = document.createElement('button');
      toggle.append(...link.childNodes);
      toggle.setAttribute('aria-controls', detail.id);
      toggle.setAttribute('aria-expanded', 'false');
      const name = toggle.querySelector('img').alt + toggle.textContent;
      toggle.setAttribute('aria-label', name + ' · ' + row.cells[1].textContent + ' · Test results');
      link.replaceWith(toggle);
      toggle.addEventListener('click', () => {
        detail.hidden = !detail.hidden;
        toggle.setAttribute('aria-expanded', String(!detail.hidden));
      });
    }
  }
  buttons.forEach(button => button.addEventListener('click', () => selectArea(button)));
  filter.addEventListener('change', () => selectArea(toolbar.querySelector('[aria-pressed=true]')));
  const params = new URLSearchParams(location.search);
  if ([...filter.options].some(o => o.value === params.get('model'))) filter.value = params.get('model');
  const requested = buttons.find(b => b.getAttribute('aria-controls') === 'board-' + params.get('area'));
  selectArea(requested || buttons[0], false);
  toolbar.hidden = false;
}
