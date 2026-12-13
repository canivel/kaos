// Run node scripts/leaderboard.cjs after updating the benchmark archive.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const timing = require('../benchmarks/terminal_bench/dev/speed-2026-12-12.results.json');
const index = path.join(__dirname, '../website/index.html');
const harnesses = [
  ['kaos','Kaos','kaos-wordmark'],
  ['codex','Codex CLI','openai'],
  ['claude','Claude Code','claude'],
  ['openhands','OpenHands SDK','openhands'],
  ['opencode','OpenCode','opencode']
];
const models = [
  ['gpt','GPT-6.1 Terra','GPT-6.1'],
  ['sonnet','Sonnet 5.5','Sonnet'],
  ['qwen','Local Qwen3.8 27B','Qwen']
];
const passed = r => r.grade.behavior && r.grade.suite && ['exit 0','end_turn'].includes(r.completion);
const percent = n => Number((n * 100).toFixed(1)) + '%';
const cents = n => (100 * n).toFixed(2) + '¢';
const seconds = n => (Math.round(n * 100) / 100).toFixed(2) + ' s';

function comparisons(archive, phases) {
  assert.equal(archive.length,252);
  return harnesses.map(([id]) => models.map(([model]) => {
    const arm = id === 'kaos' ? 'kaos-' + model : id;
    const rows = archive.filter(r => r.arm === arm && r.model === model && phases.includes(r.phase));
    if (!rows.length) return null;
    assert.equal(rows.length,12 * phases.length);
    assert.equal(new Set(rows.map(r => r.name + '-' + r.phase)).size, rows.length);
    const value = rows.filter(passed).length / rows.length;
    return {value, label:percent(value), link:'retention.html#compare=' + [model,id,phases[0]].join('-')};
  }));
}
// Each observation is one complete three-task run. Never average across profiles.
function terminal(cost) {
  const format = cost ? cents : seconds;
  function observation(id) {
    const group = timing.groups[id];
    const runs = group.jobs.map(job => timing.trials.find(r => r.job === job));
    assert.deepEqual(runs.map(r => r.task), timing.groups.claude.jobs.map(job => timing.trials.find(r => r.job === job).task));
    assert.ok(runs.every(r => r.solved && r.model === 'claude-sonnet-5-5' && r.list_usd > 0));
    assert.equal(group.passed, 13);
    const parts = runs.map(r => cost ? r.list_usd : r.seconds);
    return [cost ? parts.reduce((a,b) => a + b, 0) : group.seconds, ...parts];
  }
  const profiles = {kaos:['kaos-sample','kaos-sample-2'], claude:['claude']};
  return harnesses.map(([id]) => {
    if (!profiles[id]) return Array(4).fill(null);
    const runs = profiles[id].map(observation);
    return runs[0].map((_,i) => {
      const value = runs.reduce((sum,r) => sum + r[i], 0) / runs.length;
      return {value, label:format(value), link:'evidence.html#' + (cost ? 'cost' : 'terminal')};
    });
  });
}

function table(caption, columns, matrix, lower = false) {
  const th = columns.map(([full,short]) =>
    `<th scope="col"><span>${full}</span><abbr title="${full}">${short}</abbr></th>`).join('');
  const ranges = columns.map((_,i) => {
    const values = matrix.map(r => r[i]?.value).filter(n => n !== undefined);
    assert.ok(values.length >= 2);
    return {best:lower ? Math.min(...values) : Math.max(...values),max:lower ? Math.max(...values) : 1};
  });
  // Keep recorded comparisons together above harnesses without timing data.
  const order = harnesses.map((_,i) => i).sort((a,b) =>
    Number(matrix[b].some(Boolean)) - Number(matrix[a].some(Boolean)));
  const body = order.map(row => {
    const [id,name,logo] = harnesses[row];
    const brand = id === 'kaos' ? '<img src="assets/kaos-wordmark.svg" alt="Kaos" width="62" height="16">'
      : `<img src="assets/${logo}.svg" alt="" width="21" height="21">${name}`;
    const cells = matrix[row].map((cell,i) => {
      if (!cell) return '<td class="unmeasured" aria-label="Not measured">—</td>';
      const fill = percent(cell.value / ranges[i].max);
      const label = name + ' · ' + columns[i][0] + ' · ' + cell.label;
      return `<td><a href="${cell.link}" aria-label="${label}" class="score${cell.value === ranges[i].best ? ' best' : ''}" style="--fill:${fill}">${cell.label}</a></td>`;
    });
    const missing = matrix[row].every(c => !c);
    return `        <tr><th scope="row">${brand}</th>${missing ? '<td class="unmeasured" colspan="4">Not measured on these tasks</td>' : cells.join('')}</tr>`;
  });
  return `    <table class="leaderboard" aria-label="${caption}">
      <thead><tr><th scope="col">Harness</th>${th}</tr></thead>
      <tbody>
${body.join('\n')}
      </tbody>
    </table>`;
}

function render(html, archive = require('../benchmarks/branch_retention/extended.json')) {
  const columns = models.map(([,full,short]) => [full,short]);
  const tasks = [['Count log events','Logs'],['Cancel tasks','Async'],['Edit a million rows','Vim']];
  const boards = {
    retention: table('Bugs fixed again in a fresh session',columns,comparisons(archive,['branch','intact'])),
    fixes: table('Bugs fixed on the first request',columns,comparisons(archive,['correction'])),
    time: table('Time per run in seconds with Sonnet 5.5',[['Total time','Total'], ...tasks],terminal(false),true),
    cost: table('Estimated cost in US cents with Sonnet 5.5',[['Total cost','Total'], ...tasks],terminal(true),true)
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
