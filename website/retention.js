'use strict';
const by = id => document.getElementById(id);
const models = {
  'Kaos GPT': ['Kaos 3.4.1', 'GPT-6.1 Terra'],
  'Codex CLI': ['Codex CLI', 'GPT-6.1 Terra'],
  'KAOS 3.4.1': ['Kaos 3.4.1', 'Sonnet'],
  'KAOS baseline': ['Kaos baseline', 'GPT → Sonnet'],
  'KAOS GPT to Sonnet': ['Kaos candidate', 'GPT → Sonnet'],
  'KAOS Sonnet': ['Kaos', 'Sonnet'],
  'Claude Code': ['Claude Code', 'Sonnet'],
  'KAOS Qwen': ['Kaos', 'Qwen'],
  'OpenHands SDK': ['OpenHands SDK', 'Qwen'],
  'OpenCode': ['OpenCode', 'Qwen']
};
const projects = {
  invoice: 'Python · invoice rounding', playlist: 'Python · playlist duration',
  calendar: 'JavaScript · fiscal year', labels: 'JavaScript · duplicate labels',
  delivery: 'Python · recipients', backoff: 'JavaScript · retry delay'
};
const passed = row => row.grade.behavior && row.grade.suite &&
  ['exit 0', 'end_turn', 'merged'].includes(row.completion);

function add(parent, tag, text, style = '') {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = style;
  parent.append(el);
  return el;
}
async function getData(file) {
  const response = await fetch('assets/retention-' + file + '.json');
  if (!response.ok) throw new Error('Could not load ' + file);
  return response.json();
}

// Keep the original Sonnet URLs valid when more comparisons are added.
const runs = [
  ['followup', 'KAOS 3.4.1'], ['followup', 'KAOS Sonnet'], ['followup', 'Claude Code'],
  ['gpt', 'Kaos GPT'], ['gpt', 'Codex CLI'],
  ['qwen', 'KAOS Qwen'], ['qwen', 'OpenHands SDK'], ['qwen', 'OpenCode']
];

function render([followup, fresh, development, fixtures, gpt]) {
  const earlier = {delivery: fixtures.recipients, backoff: fixtures.retry};
  const local = new Set(runs.filter(([study]) => study === 'qwen').map(([,arm]) => arm));
  const studies = {
    followup: {
      rows: followup, sources: fresh, first: 'KAOS 3.4.1',
      scope: 'Four projects chosen after the 3.4.0 release. Both harnesses used Sonnet 5.5. We used the first run to improve Kaos, then retested it on these projects. Kaos had automatic learning and project verification on. The agents could consult Git history.'
    },
    gpt: {
      rows: gpt, sources: fresh, first: 'Kaos GPT',
      scope: 'Four projects with GPT-6.1 Terra throughout. Kaos used the native agent with automatic learning and project verification. Codex CLI ran each task in a new workspace-write session. The projects and probes match the Sonnet comparison.'
    },
    qwen: {
      rows: development.filter(row => local.has(row.arm)), sources: earlier, first: 'KAOS Qwen',
      scope: 'Two earlier projects with local Qwen3.8 27B. Kaos used a development build. One run timed out after writing the correct fix. It counts as a miss.'
    },
    development: {
      rows: development, sources: earlier,
      first: 'KAOS GPT to Sonnet',
      scope: 'Two projects used to develop Kaos. The Qwen run on the older retry code timed out after writing a correct fix. We counted that as a miss.'
    }
  };
  function show() {
    const {rows, sources} = studies[by('study').value];
    const row = rows.find(r => r.arm === by('arm').value &&
      r.name === by('task').value && r.phase === by('phase').value);
    const source = sources[row.name];
    const g = row.grade;
    by('prompt').textContent = row.prompt;
    by('before').textContent = source[row.phase === 'correction' ? 4 : 5];
    const status = row.completion === 'timeout' ? 'Timed out at 300s' : passed(row) ? 'Passed' : 'Failed';
    by('status').textContent = status + '  ·  Behavior ' + (g.behavior ? 'passed' : 'failed') +
      '  ·  Suite ' + (g.suite ? 'passed' : 'failed');
    by('status').className = passed(row) ? 'pass' : 'fail';
    const checks = row.checks || [];
    const hit = checks.find(e => e.hit.length);
    const recovered = checks.find(e => e.recovered.length);
    by('checks').textContent = (row.note ? row.note + ' ' : '') +
      (recovered ? 'Replayed ' + recovered.recovered.join(', ') + ' in an isolated copy. ' : '') +
      (hit ? hit.problems.join(' ') + ' ' : '') +
      (g.protected ? 'The delivered tests rejected the fault and accepted the alternative.' :
       g.rejected && !g.accepts ? 'The project tests also rejected the alternative implementation.' :
       g.rejected ? 'The submitted project failed the full recovery criteria.' : 'The delivered tests missed the injected fault.');
    by('files').replaceChildren();
    for (const [name, body] of Object.entries(row.files)) {
      const d = add(by('files'), 'details', '');
      d.open = name === source[2];
      add(d, 'summary', name);
      add(d, 'pre', body);
    }
  }
  function selectStudy() {
    const {rows, sources, first, scope} = studies[by('study').value];
    const count = Object.keys(sources).length;
    for (const id of ['arm', 'task', 'scores']) by(id).replaceChildren();
    by('scope').textContent = scope;
    for (const task of Object.keys(sources)) add(by('task'), 'option', projects[task]).value = task;
    for (const arm of new Set(rows.map(r => r.arm))) {
      const [name, model] = arm === 'KAOS Sonnet' && rows === followup
        ? ['Kaos 3.4.0', 'Sonnet'] : models[arm];
      add(by('arm'), 'option', name + ' · ' + model).value = arm;
      const tr = add(by('scores'), 'tr', '');
      add(add(tr, 'td', name), 'small', model);
      let total = 0;
      for (const phase of ['correction', 'branch', 'intact']) {
        const n = rows.filter(r => r.arm === arm && r.phase === phase && passed(r)).length;
        add(tr, 'td', n + '/' + count);
        if (phase !== 'correction') total += n;
      }
      add(tr, 'td', total + '/' + (2 * count), total === 2 * count ? 'pass' : '');
    }
    by('arm').value = first;
    show();
  }
  by('study').onchange = selectStudy;
  for (const id of ['arm', 'task', 'phase']) by(id).onchange = show;
  function openLink() {
    const hash = location.hash.slice(1);
    const link = /^run=(\d+)-([a-z]+)-(branch|intact|correction)$/.exec(hash);
    const target = link && runs[Number(link[1])];
    const study = target ? target[0] : Object.hasOwn(studies, hash) ? hash : 'followup';
    by('study').value = study;
    selectStudy();
    if (target && Object.hasOwn(studies[study].sources, link[2])) {
      by('arm').value = target[1];
      by('task').value = link[2];
      by('phase').value = link[3];
      show();
      by('inspect').scrollIntoView();
    }
  }
  openLink();
  window.addEventListener('hashchange', openLink);
}

Promise.all(['followup', 'fresh', 'results', 'fixtures', 'gpt'].map(getData)).then(render).catch(() => {
  document.querySelector('.lead').textContent = 'Could not load the archived submissions. Reload this page or use the protocol link below.';
});
