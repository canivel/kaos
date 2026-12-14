const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const read = file => fs.readFileSync(path.join(__dirname,'..',file),'utf8');
test('initial page contains no eager media or third-party players',()=>{
  const home=read('index.html');
  assert.doesNotMatch(home,/<iframe|<video[^>]*autoplay|<link[^>]+as="video"|<script[^>]+https:/i);
  const videos = home.match(/<video\b[^>]*>/g);
  assert.equal(videos.length,4);
  for(const video of videos)assert.match(video,/preload="none"/);
  assert.doesNotMatch(read('weave.js'),/\.play\(/);
});
test('Arena and Team keep two downloadable formats, captions and chapter navigation',()=>{
  const home=read('index.html');
  for(const name of ['arena','team']){
    assert.ok(home.includes('data-demo="'+name+'"'));
    for(const ext of ['.mp4','-mobile.mp4','.vtt','.jpg']){
      assert.ok(home.includes('assets/'+name+ext));
    }
  }
  assert.equal(home.match(/<button data-time=/g).length,20);
});
test('all published demos use the same IDs for outbound links and on-demand embeds',()=>{
  const player=read('site.js'), home=read('index.html');
  for(const [demo,id] of [['arena','KfhjTX3Y_Ws'],['team','sM1pOnIu4K8'],['agents','jOm61-NxBro']]){
    assert.ok(player.includes(demo+": '"+id+"'"));
    assert.ok(home.includes('href="https://youtu.be/'+id+'"'));
  }
  assert.ok(player.includes('https://www.youtube-nocookie.com/embed/'));
  assert.ok(read('vercel.json').includes('frame-src https://www.youtube-nocookie.com;'));
});

test('the parallel agents demo and benchmark copies match their sources',()=>{
  for(const ext of ['.mp4','.vtt','.jpg']) {
    assert.ok(read('index.html').includes('assets/agents'+ext));
    assert.ok(fs.statSync(path.join(__dirname,'../assets/agents'+ext)).size>0);
  }
  for(const name of ['fixtures','results','fresh','followup','gpt','extended']){
    assert.deepEqual(JSON.parse(read('assets/retention-'+name+'.json')),
                     JSON.parse(read('../benchmarks/branch_retention/'+name+'.json')));
  }
});

test('the development retest follows the hero and matches all archived attempts',()=>{
  const home=read('index.html');
  assert.match(home,/<\/section>\s*<section class="wrap fixes" id="benchmarks"/);
  const board=home.split('id="benchmarks"')[1].split('</section>')[0];
  assert.match(board,/Development retest/);
  assert.match(board,/tuned Kaos/);
  const get=(attempt,group)=>require('../../benchmarks/matched/paired-results/'+attempt+'/'+group+'/paired.json').runs;
  const runs=['original','transfer','independent','confirmation'].flatMap(group=>get('verified',group));
  assert.doesNotMatch(board,/First attempts|Earlier Kaos builds/i);
  assert.ok(board.includes('github.com/canivel/kaos/tree/main/benchmarks/matched/paired-results'));
  for (const name of ['Kaos','OpenCode']){
    function stats(rows,count){
      const group=rows.filter(r=>r.harness===name.toLowerCase());
      assert.equal(group.length,count);
      assert.equal(new Set(group.map(r=>r.task)).size,count);
      const fixed=group.filter(r=>r.passed);
      const percent=n=>(100*n/count).toFixed(1)+'%';
      const sum=k=>group.reduce((s,r)=>s+r[k],0);
      return [percent(fixed.length),percent(fixed.filter(r=>r.grade.protected).length),
              (sum('seconds')/fixed.length).toFixed(2)+' s',
              ((7*sum('input')+28*sum('output'))/1e6/fixed.length).toFixed(4)+'¢'];
    }
    const row=board.split('<th scope="row">'+name+'</th>')[1].split('</tr>')[0];
    assert.deepEqual([...row.matchAll(/<td [^>]+>([^<]+)<\/td>/g)].map(m=>m[1]),stats(runs,49));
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
    assert.ok(section.includes('assets/factory'+ext));
    assert.ok(fs.statSync(path.join(__dirname,'../assets/factory'+ext)).size>0);
  }
  assert.match(section,/data-time="78"/);
  assert.match(read('assets/factory.vtt'),/refactor/);
  assert.match(section,/scripted worker edits/);
});

test('both factory benchmark rows match the same projects and replay denominator',()=>{
  const results=JSON.parse(read('../benchmarks/factory/expanded-results.json'));
  const rows=read('index.html').split('id="factory-results"')[1].split('</section>')[0].match(/<tr><th scope="row">.*?<\/tr>/g);
  assert.equal(rows.length,2);
  const rate=(n,d)=>(100*n/d).toFixed(1).replace(/\.0$/,'')+'%';
  ['native','factory'].forEach((arm,i)=>{
    const attempts=results.rows.filter(row=>row.arm===arm);
    assert.equal(new Set(attempts.map(r=>r.case)).size,16);
    const verified=attempts.filter(r=>r.verified&&r.oracle);
    const hits=verified.flatMap(r=>Object.entries(r.replay).filter(([name,v])=>name!=='clean'&&v.outcome==='hit'));
    const times=attempts.map(r=>r.seconds).sort((a,b)=>a-b);
    const tokens=attempts.reduce((n,r)=>n+r.input+r.output,0);
    for(const value of [rate(verified.length,16),rate(hits.length,32),tokens.toLocaleString('en-US'),results.arms[arm].median_seconds.toFixed(1)+' s']){
      assert.ok(rows[i].includes('>'+value+'</td>'),value);
    }
    assert.ok(Math.abs(results.arms[arm].median_seconds-(times[7]+times[8])/2)<.006);
  });
});
