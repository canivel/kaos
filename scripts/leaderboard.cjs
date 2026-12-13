// Regenerate the static tables after changing either archive.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const harnesses = [
  ['kaos', 'Kaos', 'kaos-wordmark'],
  ['codex', 'Codex CLI', 'openai'],
  ['claude', 'Claude Code', 'claude'],
  ['openhands', 'OpenHands SDK', 'openhands'],
  ['opencode', 'OpenCode', 'opencode']
];
const models = {
  gpt: ['GPT-6.1 Terra', 'GPT-6.1'],
  sonnet: ['Sonnet 5.5', 'Sonnet'],
  qwen: ['Qwen3.8 27B', 'Qwen']
};
const pct = n => Number((n * 100).toFixed(1)) + '%';
const price = r => (7 * r.input + 28 * r.output) / 1e6; // cents
const sum = (rows, get) => rows.reduce((s,r) => s + get(r), 0);
const rate = (rows, test) => rows.filter(test).length / rows.length;
const text = (full, short) => short ? `<span>${full}</span><abbr title="${full}">${short}</abbr>` : full;
function brand([id,name,logo]) {
  return id === 'kaos' ? '<img src="assets/kaos-wordmark.svg" alt="Kaos" width="62" height="16">'
    : `<img src="assets/${logo}.svg" alt="" width="21" height="21">${name}`;
}
function table(title, columns, rows) {
  return `    <table class="leaderboard" aria-label="${title}">
      <thead><tr>${columns.map(c => '<th scope="col">'+c+'</th>').join('')}</tr></thead>
      <tbody>
${rows.map(([name,...cells]) => '        <tr><th scope="row">'+name+'</th>'+cells.map(c => '<td>'+c+'</td>').join('')+'</tr>').join('\n')}
      </tbody>
    </table>`;
}
function score(url, label, value, fill, best) {
  assert.ok(Number.isFinite(fill) && fill >= 0 && fill <= 1);
  return `<a href="${url}" class="score${best ? ' best' : ''}" aria-label="${label} · ${value}" style="--fill:${pct(fill)}">${value}</a>`;
}
function retention(archive) {
  assert.equal(archive.length, 252);
  const rows = harnesses.slice(1).map(h => {
    const [id,name] = h;
    const model = archive.find(r => r.arm === id).model;
    const pair = [id, 'kaos-'+model].map(arm => {
      const runs = archive.filter(r => r.arm === arm && r.model === model && ['branch','intact'].includes(r.phase));
      assert.equal(runs.length,24);
      assert.equal(new Set(runs.map(r=>r.name+r.phase)).size,24);
      return rate(runs, r => r.grade.behavior && r.grade.suite && ['exit 0','end_turn'].includes(r.completion));
    });
    const links = pair.map((v,i) => score('retention.html#compare='+model+'-'+(i?'kaos':id)+'-branch',
      (i?'Kaos':name)+' · '+models[model][0], pct(v), v, v===Math.max(...pair)));
    return [brand(h),text(...models[model]),...links];
  });
  return table('Fix retention with the same model in each row',
    ['Harness','Model',text('Harness retention','Harness %'),text('Kaos retention','Kaos %')],rows);
}

function summarize(runs) {
  assert.equal(runs.length,75);
  const tasks = [...new Set(runs.map(r => r.task))];
  assert.equal(tasks.length,15);
  for (const task of tasks) {
    const group = runs.filter(r => r.task === task);
    assert.deepEqual(group.map(r=>r.harness).sort(),harnesses.map(h=>h[0]).sort());
    assert.equal(new Set(group.map(r=>r.prompt)).size,1);
    for (const r of group) {
      assert.ok(r.seconds > 0 && r.output > 0 && r.input > 0);
      assert.equal(r.usage.length,r.calls);
      assert.equal(sum(r.usage,x=>x[0]),r.input);
      assert.equal(sum(r.usage,x=>x[1]),r.output);
      assert.equal(r.passed,r.exit === 0 && r.grade.behavior && r.grade.suite);
    }
  }
  return harnesses.map(h => {
    const group = runs.filter(r => r.harness === h[0]);
    const n = group.filter(r => r.passed).length;
    const wins = get => rate(group,r => r.passed && !runs.some(other =>
      other.task===r.task && other.passed && get(other)<get(r)));
    const seconds = sum(group,r=>r.seconds);
    const cost = sum(group,price);
    return {h, n, seconds, cost, correct:n/15, code:rate(group,r=>r.grade.suite && r.grade.behavior),
      protected:rate(group,r=>r.passed && r.grade.protected), fastest:wins(r=>r.seconds), cheapest:wins(price),
      input:sum(group,r=>r.input), output:sum(group,r=>r.output)};
  });
}

function measured(summary, area) {
  const cost = area==='cost';
  const fixes = area==='fixes';
  const title = fixes ? 'First request success' : cost ? 'Estimated US cents per correct fix' : 'Seconds per correct fix';
  const rows = summary.filter(r => fixes || r.n).map(r => {
    const values = fixes ? [r.correct,r.code,r.protected] :
      [(cost?r.cost:r.seconds)/r.n,cost?r.cheapest:r.fastest,r.correct];
    return {h:r.h,values};
  });
  const columns = fixes ? [['Bugs fixed','Fixed'],['Correct code','Correct code'],['Regression caught','Bug caught']] :
    [[cost?'Cost per fix':'Time per fix',cost?'¢ per fix':'Sec / fix'],[cost?'Cheapest on':'Fastest on',cost?'Cheapest':'Fastest'],['Bugs fixed','Fixed']];
  rows.sort((a,b) => (fixes?-1:1)*(a.values[0]-b.values[0]));
  const body = rows.map(({h,values})=>[brand(h), ...values.map((v,i)=>{
    const lower = !fixes && !i;
    const col = rows.map(r=>r.values[i]);
    const best = lower ? Math.min(...col) : Math.max(...col);
    const value = lower ? (cost?v.toFixed(2)+'¢':v.toFixed(1)+' s') : pct(v);
    return score('evidence.html#matched-'+h[0], h[1]+' · '+columns[i][0],value, lower?v/Math.max(...col):v,v===best);
  })]);
  return table(title,['Harness',...columns.map(c=>text(...c))],body);
}
function insert(html, name, markup) {
  const start = '<!-- leaderboard ' + name + ' -->';
  const from = html.indexOf(start);
  const to = html.indexOf('<!-- end leaderboard -->',from);
  assert.ok(from >= 0 && to > from);
  return html.slice(0,from + start.length)+'\n'+markup+'\n    '+html.slice(to);
}
function render(html, archive=require('../benchmarks/branch_retention/extended.json'), runs=require('../benchmarks/matched/results.json')) {
  const summary = summarize(runs);
  html = insert(html,'retention',retention(archive));
  for(const area of ['fixes','time','cost']) html = insert(html,area,measured(summary,area));
  return html;
}
const format = n => n.toLocaleString('en-US');
function evidence(html, runs = require('../benchmarks/matched/results.json')) {
  const summary = summarize(runs);
  const table = (headers,rows) => `<div class="tablewrap" tabindex="0" role="region" aria-label="${headers.slice(1).join(', ')}"><table>
      <thead><tr>${headers.map(h=>'<th scope="col">'+h+'</th>').join('')}</tr></thead>
      <tbody>
${rows.join('\n')}
      </tbody></table></div>`;
  const totals = table(['Harness','Fixed','Correct code','Regression caught','Total time','Input tokens','Output tokens','Est. total','Time per fix','Est. per fix'],
    summary.map(({h:[id,name],correct,code,protected:guarded,seconds,input,output,cost,n}) => {
      assert.ok(n>0);
      return `        <tr id="matched-${id}"><td>${name}</td><td>${pct(correct)}</td><td>${pct(code)}</td><td>${pct(guarded)}</td><td>${seconds.toFixed(1)} s</td><td>${format(input)}</td><td>${format(output)}</td><td>${cost.toFixed(2)}¢</td><td>${(seconds/n).toFixed(1)} s</td><td>${(cost/n).toFixed(2)}¢</td></tr>`;
    }));
  const tasks = [...new Set(runs.map(r=>r.task))];
  const details = tasks.map(task=>{
    const group = runs.filter(r=>r.task===task);
    const prompt = group[0].prompt.replaceAll('&','&amp;').replaceAll('<','&lt;');
    const rows = harnesses.map(([id,name])=>{
      const r = group.find(r=>r.harness===id);
      const result = v => v ? 'Pass' : 'Fail';
      return `        <tr><td>${name}</td><td>${result(r.passed)}</td><td>${r.exit===0?"Yes":r.exit===124?"Timeout":"Stopped"}</td><td>${result(r.grade.suite)}</td><td>${result(r.grade.behavior)}</td><td>${r.seconds.toFixed(2)} s</td><td>${price(r).toFixed(3)}¢</td><td>${format(r.input)}</td><td>${format(r.output)}</td></tr>`;
    });
    return `    <details><summary>${prompt.split('.')[0].slice(4)} · ${pct(rate(group,r=>r.passed))} fixed it</summary>
      <p>${prompt}</p>
      ${table(['Harness','Fixed','Finished','Tests','Unseen','Time','Est. cost','Input tokens','Output tokens'],rows)}
    </details>`;
  });
  return insert(insert(html,'totals',totals),'details',details.join('\n'));
}
if (require.main===module) {
  const index = path.join(__dirname,'../website/tests/leaderboard.html');
  const report = path.join(__dirname,'../website/evidence.html');
  fs.writeFileSync(report,evidence(fs.readFileSync(report,'utf8')));
  fs.writeFileSync(index,render(fs.readFileSync(index,'utf8')));
}
module.exports = {render,summarize,evidence};
