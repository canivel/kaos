const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const read = file => fs.readFileSync(path.join(__dirname,'..',file),'utf8');
test('initial page contains no eager media or third-party players',()=>{
  const home=read('index.html');
  assert.doesNotMatch(home,/<iframe|<video[^>]*autoplay|<link[^>]+as="video"|<script[^>]+https:/i);
  assert.doesNotMatch(home,/<video|\.mp4|Use the local player/);
  assert.equal(home.match(/class="video-cover"/g).length,4);
  assert.doesNotMatch(read('weave.js'),/\.play\(/);
  assert.match(read('vercel.json'),/media-src 'none'/);
  assert(!fs.readdirSync(path.join(__dirname,'..'),{recursive:true}).some(name=>/\.(mp4|webm|mov)$/i.test(name)));
  assert.equal(home.match(/<button data-time=/g).length,20);
});
test('all published demos use the same IDs for outbound links and on-demand embeds',()=>{
  const player=read('site.js'), home=read('index.html');
  for(const [demo,id] of [['factory','0xy1PuGa4o8'],['arena','KfhjTX3Y_Ws'],['team','sM1pOnIu4K8'],['agents','jOm61-NxBro']]){
    assert.ok(home.split('data-demo="'+demo+'"')[1].split("</figure>")[0].includes("https://youtu.be/"+id));
    assert.ok(home.includes('href="https://youtu.be/'+id+'"'));
  }
  assert.ok(player.includes('https://www.youtube-nocookie.com/embed/'));
  assert.ok(read('vercel.json').includes('frame-src https://www.youtube-nocookie.com;'));
});

test('the parallel agents demo and benchmark copies match their sources',()=>{
  for(const ext of ['.mp4','.vtt','.jpg']) {
    if(ext==='.jpg') assert.ok(read('index.html').includes('assets/agents'+ext));
    assert.ok(fs.statSync(path.join(__dirname,(ext==='.mp4'?'../../media/':'../assets/')+'agents'+ext)).size>0);
  }
  for(const name of ['fixtures','results','fresh','followup','gpt','extended']){
    assert.deepEqual(JSON.parse(read('assets/retention-'+name+'.json')),
                     JSON.parse(read('../benchmarks/branch_retention/'+name+'.json')));
  }
});

test('the comparison follows the hero and matches all 396 first attempts',()=>{
  const home=read('index.html');
  assert.match(home,/<\/section>\s*<section class="wrap fixes" id="benchmarks"/);
  const fresh=home.split('id="benchmarks"')[1].split('</section>')[0];
  const report=read('../docs/benchmarks-41.md');
  assert.match(fresh,/Five new projects/);
  assert.match(fresh,/20 percentage points/);
  const rows=[...fresh.matchAll(/<tr><th scope="row">(.+?)<\/th>(.*?)<\/tr>/g)];
  assert.equal(rows.length,3);
  for(const [,name,cells] of rows) {
    const data=[...cells.matchAll(/<td[^>]+>([^<]+)<\/td>/g)].map(m=>m[1]);
    assert.equal(data.length,3);
    assert.ok(report.includes('| '+[name==='Kaos'?'Kaos Factory':name,...data].join(' | ')+' |'));
  }
  const board=read('docs.html').split('id="earlier-benchmarks"')[1].split('</section>')[0];
  assert.match(board,/132 projects/);
  assert.match(board,/four Kaos 4\.0 development builds/);
  const trials=['frontier','interaction','prose','sequence'];
  const runs=trials.flatMap(k=>require('../../benchmarks/factory/products/'+k+'-results/scores.json'));
  assert.equal(runs.length,396);
  const docs=board.split('<h3>Completion rate by trial')[1];
  for(const [name,arm] of [['Kaos','adaptive'],['OpenHands','openhands'],['OpenCode','opencode']]){
    const group=runs.filter(r=>r.arm===arm);
    assert.equal(group.length,132);
    assert.equal(new Set(group.map(r=>r.contract)).size,132);
    const percent=(rows,key)=>(100*rows.filter(r=>r[key]).length/rows.length).toFixed(1)+'%';
    const times=group.map(r=>r.seconds).sort((a,b)=>a-b);
    const cells=source=>source.split('<th scope="row">'+name+'</th>')[1].split('</tr>')[0]
      .match(/<td[^>]*>[^<]+/g).map(t=>t.split('>')[1]);
    assert.deepEqual(cells(board),[percent(group,'passed'),((times[65]+times[66])/2).toFixed(1)+' s',
      (group.reduce((n,r)=>n+r.calls,0)/132).toFixed(1),percent(group,'source_passed')]);
    assert.deepEqual(cells(docs),trials.map(k=>percent(
      require('../../benchmarks/factory/products/'+k+'-results/scores.json').filter(r=>r.arm===arm),'passed')));
  }
});
test('the live site excludes the earlier archived pages',()=>{
  for(const file of ['index.html','download.html','sitemap.xml']){
    assert.doesNotMatch(read(file),/evidence\.html|retention\.html|\/(evidence|retention)<\/loc>/);
  }
  const excluded=read('.vercelignore').split('\n');
  for(const entry of ['tests','retention.html','evidence.html','retention.js','assets/retention-*.json']){
    assert.ok(excluded.includes(entry));
  }
});
test('the archived leaderboard includes only measured comparisons',()=>{
  const home=read('tests/leaderboard.html'),report=read('evidence.html');
  const {render,evidence}=require('../../scripts/leaderboard.cjs');
  assert.equal(render(home),home);
  assert.equal(evidence(report),report);
  const panels=home.split('<div class="board-panel"').slice(1);
  assert.equal(panels.length,4);
  for(const [i,area] of ['retention','fixes','time','cost'].entries()){
    assert.ok(home.includes('aria-controls="board-'+area+'"'));
    assert.ok(panels[i].startsWith(' id="board-'+area+'">'));
    const table=panels[i].split('<tbody>')[1].split('</tbody>')[0];
    assert.equal(table.match(/<tr>/g).length,i===0?4:5);
    for(const name of ['Claude Code','Codex CLI','OpenHands SDK','OpenCode',...(i?['alt="Kaos"']:[])]){
      assert.equal(table.split('</th>').slice(0,-1).filter(row=>row.split('<th scope="row">').pop().includes(name)).length,1);
    }
    assert.doesNotMatch(table,/\d+\/\d+|unmeasured|—|Not measured|NaN|Infinity/);
    assert.equal(table.match(/%<\/a>/g).length,[8,15,10,10][i]);
  }
  const runs=require('../../benchmarks/matched/results.json');
  assert.equal(runs.length,75);
  assert.equal(report.split('id="matched"')[1].split('</section>')[0].match(/<details>/g).length,15);
  for (const arm of ['kaos','opencode','openhands','codex','claude']) {
    const group=runs.filter(r=>r.harness===arm);
    const passed=group.filter(r=>r.passed).length;
    const row=report.split('id="matched-'+arm+'">')[1].split('</tr>')[0];
    for (let i=1;i<=5;i++) assert.equal(group.filter(r=>r.order===i).length,3);
    const sum=k=>group.reduce((s,r)=>s+r[k],0);
    const cost=(sum('input')*7+sum('output')*28)/1e6/passed;
    assert.ok(row.includes((sum('seconds')/passed).toFixed(1)+' s</td>'));
    assert.ok(row.includes(cost.toFixed(2)+'¢</td>'));
    assert.ok(row.includes(Number((100*passed/15).toFixed(1))+'%</td>'));
  }
});
test('every retention percentage links to the corresponding same-model submissions',()=>{
  const home=read('tests/leaderboard.html');
  const data=JSON.parse(read('assets/retention-extended.json'));
  for(const arm of new Set(data.map(r=>r.arm))){
    const rows=data.filter(r=>r.arm===arm&&r.phase!=='correction');
    assert.equal(rows.length,24);
    const n=rows.filter(r=>['end_turn','exit 0'].includes(r.completion)&&r.grade.behavior&&r.grade.suite).length;
    const key=[rows[0].model,arm.split('-')[0],'branch'].join('-');
    const parts=home.split('href="retention.html#compare='+key+'"');
    assert.equal(parts.length,arm==='kaos-qwen'?3:2,key);
    for (const part of parts.slice(1)) assert.equal(part.split('>')[1].split('<')[0],Number((n/24*100).toFixed(1))+'%',key);
  }
});

test('the software factory demo has captions and a chapter for the later refactor',()=>{
  const section=read('index.html').split('id="factory"')[1].split('</section>')[0];
  for(const ext of ['.mp4','.jpg','.vtt']){
    if(ext==='.jpg') assert.ok(section.includes('assets/factory'+ext));
    assert.ok(fs.statSync(path.join(__dirname,(ext==='.mp4'?'../../media/':'../assets/')+'factory'+ext)).size>0);
  }
  assert.match(section,/data-time="78"/);
  assert.match(read('assets/factory.vtt'),/refactor/);
  assert.match(section,/scripted worker edits/);
});

test('Factory results match all four workflows, including failed attempts and replay controls',()=>{
  const records=file=>read('../benchmarks/factory/'+file+'.jsonl').trim().split('\n').map(JSON.parse);
  const attempts=records('feature-results'), replay=records('transfer-results');
  const section=read('tests/factory-history.html').split('id="factory-results"')[1].split('</section>')[0];
  const rows=section.match(/<tr><th scope="row">.*?<\/tr>/g);
  const key=r=>[r.project,r.task,r.seed].join('/');
  const keys=new Set(replay.map(key));
  assert.equal(keys.size,120);
  assert.equal(attempts.length,480);
  assert.equal(rows.length,4);
  const rate=n=>(100*n/120).toFixed(1).replace(/\.0$/,'')+'%';
  ['single','swarm','without','factory'].forEach((arm,i)=>{
    const runs=attempts.filter(r=>r.arm===arm);
    assert.deepEqual(new Set(runs.map(key)),keys);
    const correct=runs.filter(r=>r.verified&&r.oracle),exact=correct.filter(r=>r.scoped);
    const times=runs.map(r=>r.seconds).sort((a,b)=>a-b);
    const values=[rate(correct.length),rate(exact.length),((times[59]+times[60])/2).toFixed(1)+' s'];
    assert.deepEqual([...rows[i].matchAll(/<td [^>]*>(.*?)<\/td>/g)].map(m=>m[1]),values);
    if(arm==='factory'){
      const saved=replay.filter(r=>r.eligible);
      assert.deepEqual(new Set(saved.map(key)),new Set(exact.filter(r=>r.checks).map(key)));
      assert.ok(saved.every(r=>r.team_returning.hits===1&&!r.team_clean.hits&&!r.team_clean.errors&&!r.personal_returning.hits));
      assert.ok(section.includes(saved.length+' of its '+exact.length+' exact passes'));
    }
  });
});

test('Factory release results use the fresh paired rows and all-attempt replay coverage',()=>{
  const html=read('tests/factory-history.html').split('id="factory-paired"')[1].split('</section>')[0];
  const scores=JSON.parse(read('../benchmarks/factory/december-summary.json'));
  const rows=html.match(/<tr><th scope="row">.*?<\/tr>/g);
  assert.equal(rows.length,2);
  assert.ok(scores.passed);
  for(const [i,key,build] of [[1,'baseline','base38'],[0,'candidate','candidate39']]){
    const r=scores.factory[key];
    const replay=scores.transfer[build].team;
    assert.equal(r.runs,120);
    assert.equal(rows[i].match(/data-label=/g).length,3);
    assert.ok(rows[i].includes(r.percent.toFixed(1)+'%'));
    assert.ok(rows[i].includes(Math.round(r.tokens_per_strict_success).toLocaleString('en-US')));
    assert.ok(rows[i].includes(replay.percent_of_all_attempts.toFixed(1)+'%'));
  }
  for(const id of ['-1KsyJFTXXA','oo78RoeOl2U']){
    for(const page of ['docs.html','developers.html'])assert.ok(read(page).includes('https://youtu.be/'+id));
  }
});
