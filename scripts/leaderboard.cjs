// Render the static homepage tables from the same submissions as the run viewer.
// Run "node scripts/leaderboard.cjs" when the benchmark archive changes.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const archive = '../benchmarks/branch_retention/';
const timing = require('../benchmarks/terminal_bench/dev/speed-2026-12-12.results.json');
const index = path.join(__dirname, '../website/index.html');
const studies = [
  ['gpt', 'GPT-6.1 Terra', 'gpt', [
    [3, 'Kaos GPT', 'Kaos', '3.4.1', 'kaos'], [4, 'Codex CLI', 'Codex CLI', '', 'openai']]],
  ['followup', 'Sonnet 5.5', 'followup', [
    [0, 'KAOS 3.4.1', 'Kaos', '3.4.1', 'kaos'], [1, 'KAOS Sonnet', 'Kaos', '3.4.0', 'kaos'],
    [2, 'Claude Code', 'Claude Code', '', 'claude']]],
  ['qwen', 'Local Qwen3.8 27B', 'results', [
    [5, 'KAOS Qwen', 'Kaos', 'dev', 'kaos'], [6, 'OpenHands SDK', 'OpenHands SDK', '', 'openhands'],
    [7, 'OpenCode', 'OpenCode', '', 'opencode']]]
];
const tasks = {
  invoice: ['Invoice rounding', 'Python'], labels: ['Duplicate labels', 'JavaScript'],
  calendar: ['Fiscal year', 'JavaScript'], playlist: ['Playlist timing', 'Python'],
  delivery: ['Enabled recipients', 'Python'], backoff: ['Retry delay', 'JavaScript']
};
const phaseNames = {correction:'First fix', branch:'Without new tests', intact:'With new tests'};
const passed = r => r.grade.behavior && r.grade.suite && ['exit 0','merged','end_turn'].includes(r.completion);
const ratio = rows => [rows.filter(passed).length, rows.length];
const usd = n => '$' + n.toFixed(4);
const seconds = n => n.toFixed(2) + ' s';

function fixes(initial) {
  return studies.map(([id, model, file, arms]) => {
    const results = require(archive + file + '.json');
    const phases = initial ? ['correction'] : ['branch','intact'];
    const rows = arms.map(([key, arm, name, version, logo]) => {
      const runs = results.filter(r => r.arm === arm && phases.includes(r.phase));
      const projects = Object.keys(tasks).filter(t => runs.some(r => r.name === t));
      assert.equal(runs.length, (id === 'qwen' ? 2 : 4) * phases.length);
      const categories = initial ? ['Python', 'JavaScript'] : phases;
      const scores = categories.map(c => ratio(runs.filter(r => initial ? tasks[r.name][1] === c : r.phase === c)));
      const [total, count] = ratio(runs);
      const values = [100 * total / count, ...scores.map(([hits]) => hits)];
      const labels = [values[0] + '%', ...scores.map(pair => pair.join('/'))];
      const details = projects.map(task => {
        const links = phases.map(phase => {
          const matches = runs.filter(r => r.name === task && r.phase === phase);
          assert.equal(matches.length, 1);
          const ok = passed(matches[0]);
          return `<a href="retention.html#run=${key}-${task}-${phase}" aria-label="${tasks[task][0]} · ${phaseNames[phase]} · ${ok ? 'Passed' : 'Missed'}" class="${ok ? 'pass' : 'miss'}">${ok ? 'Passed' : 'Missed'} ↗</a>`;
        });
        return `<div><span>${tasks[task][0]} <small>${tasks[task][1]}</small></span>${links.join('')}</div>`;
      });
      return {name, version, logo, labels, values, count: total + '/' + count, details, key, link: 'retention.html#' + id};
    });
    return {id, model, rows};
  });
}

function terminal(cost) {
  const rows = ['kaos-sample','kaos-sample-2','claude','kaos','kaos-2'].map(id => {
    const group = timing.groups[id];
    const runs = group.jobs.map(job => timing.trials.find(r => r.job === job));
    assert.deepEqual(runs.map(r => r.task), timing.groups.claude.jobs.map(job => timing.trials.find(r => r.job === job).task));
    assert.ok(runs.every(r => r.solved && r.model === 'claude-sonnet-5-5' && r.list_usd > 0));
    assert.equal(group.passed, 13);
    const parts = runs.map(r => cost ? r.list_usd : r.seconds);
    const total = parts.reduce((a,b) => a + b, 0);
    if (!cost) assert.equal(seconds(total), seconds(group.seconds));
    const values = [total, ...parts];
    const labels = values.map(cost ? usd : seconds);
    const claude = id === 'claude';
    const version = claude ? '' : (id.includes('sample') ? 'sample' : 'shell') + (id.endsWith('-2') ? ' 2' : ' 1');
    const tokens = runs.reduce((sum,r) => sum + r.input_tokens + r.output_tokens, 0);
    return {name: claude ? 'Claude Code' : 'Kaos', logo: claude ? 'claude' : 'kaos', version, labels, values,
      count: cost ? tokens.toLocaleString('en-US') + ' tokens' : '', link: 'evidence.html#terminal'};
  });
  return [{id:'followup', model:'Sonnet 5.5', rows}];
}

function table(area, caption, columns, groups, lower = false) {
  const header = columns.map((label, i) => `<th scope="col"${i === 0 ? ' aria-sort="' + (lower ? 'ascending' : 'descending') + '"' : ''}>${label}</th>`).join('');
  const bodies = groups.map(({id, model, rows}) => {
    const best = rows[0].values.map((_, i) => (lower ? Math.min : Math.max)(...rows.map(r => r.values[i])));
    const max = lower ? Math.max(...rows.map(r => r.values[0])) : 100;
    const content = rows.sort((a,b) => (lower ? 1 : -1) * (a.values[0] - b.values[0])).map(row => {
      const cells = row.labels.map((label,i) => {
        const className = row.values[i] === best[i] ? 'best' : '';
        if (i) return `<td data-label="${columns[i]}" class="${className}"><span>${label}</span></td>`;
        return `<td class="metric ${className}"><div><b>${label}</b><small>${row.count}</small></div><i style="--fill:${(100 * row.values[0] / max).toFixed(2)}%"></i></td>`;
      });
      const brand = row.logo === 'kaos' ? '<img src="assets/kaos-wordmark.svg" alt="Kaos" width="62" height="16">'
        : `<img src="assets/${row.logo}.svg" alt="" width="21" height="21">${row.name}`;
      const title = `${brand}${row.version ? ' <small>' + row.version + '</small>' : ''}`;
      const target = area + '-' + row.key;
      const detail = row.details ? `
        <tr id="${target}" class="run-list" hidden><td colspan="${columns.length + 2}"><div class="cases">
          <div><b>Test</b>${(area === 'fixes' ? ['First fix'] : columns.slice(1)).map(s => '<b>' + s + '</b>').join('')}</div>
          ${row.details.join('\n          ')}
        </div></td></tr>` : '';
      return `        <tr data-values="${row.values.join(' ')}">
          <th scope="row"><a href="${row.link}"${detail ? ' data-runs="' + target + '"' : ''}>${title}</a></th>
          <td class="board-model">${model}</td>
          ${cells.join('')}
        </tr>${detail}`;
    });
    return `      <tbody data-model="${id}">\n${content.join('\n')}\n      </tbody>`;
  });
  return `    <table class="leaderboard" aria-label="${caption}">
      <thead><tr><th scope="col">Harness</th><th scope="col">Model</th>${header}</tr></thead>
${bodies.join('\n')}
    </table>`;
}

function render(html) {
  const boards = {
    retention: table('retention', 'Fixes recovered in a new session', ['Recovered', 'Without new tests', 'With new tests'], fixes(false)),
    fixes: table('fixes', 'Bugs fixed on the first request', ['Fixed', 'Python', 'JavaScript'], fixes(true)),
    time: table('time', 'Agent time in seconds', ['Total time', 'Log counts', 'Async tasks', 'Vim macros'], terminal(false), true),
    cost: table('cost', 'Estimated list price in USD', ['Total cost', 'Log counts', 'Async tasks', 'Vim macros'], terminal(true), true)
  };
  for (const [name, markup] of Object.entries(boards)) {
    const start = '<!-- leaderboard ' + name + ' -->';
    const end = '<!-- end leaderboard -->';
    const from = html.indexOf(start);
    const to = html.indexOf(end, from);
    assert.ok(from >= 0 && to > from);
    html = html.slice(0, from + start.length) + '\n' + markup + '\n    ' + html.slice(to);
  }
  return html;
}
if (require.main === module) fs.writeFileSync(index, render(fs.readFileSync(index, 'utf8')));
module.exports = {render};
