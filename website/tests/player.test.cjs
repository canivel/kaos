const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const read = file => fs.readFileSync(path.join(__dirname,'..',file),'utf8');
test('initial page contains no eager media or third-party players',()=>{
  const home=read('index.html');
  assert.doesNotMatch(home,/<iframe|<video[^>]*autoplay|<link[^>]+as="video"|<script[^>]+https:/i);
  const videos = home.match(/<video\b[^>]*>/g);
  assert.equal(videos.length,3);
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
  assert.equal(home.match(/<button data-time=/g).length,15);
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

test('the static leaderboard follows the hero and matches both benchmark archives',()=>{
  const home=read('index.html');
  assert.match(home,/<section class="hero">(?:(?!<\/section>)[\s\S])*<\/section>\s*<section id="benchmarks"/);
  assert.equal(require('../../scripts/leaderboard.cjs').render(home),home);
  const panels=home.split('<div class="board-panel"').slice(1);
  assert.equal(panels.length,4);
  for(const [i,area] of ['retention','fixes','time','cost'].entries()){
    assert.ok(home.includes('aria-controls="board-'+area+'"'));
    assert.ok(panels[i].startsWith(' id="board-'+area+'">'));
    const table=panels[i].split('<tbody>')[1].split('</tbody>')[0];
    assert.equal(table.match(/<tr>/g).length,5);
    for(const name of ['alt="Kaos"','Claude Code','Codex CLI','OpenHands SDK','OpenCode']){
      assert.equal(table.split('</th>').filter((_,j)=>j<5).filter(row=>row.split('<th scope="row">').pop().includes(name)).length,1);
    }
    if(i<2) assert.doesNotMatch(table,/\d+\/\d+/);
    else assert.equal(table.match(/Not measured on these tasks/g).length,3);
  }
  assert.ok(panels[2].includes('32.91 s'));
  assert.ok(panels[3].includes('4.33¢'));
  assert.ok(panels[3].includes('12.61¢'));
  const runs=require('../../benchmarks/terminal_bench/dev/speed-2026-12-12.results.json');
  const records=read('evidence.html').split('id="cost"')[1].split('</table>')[0];
  for(const id of ['kaos-sample','kaos-sample-2','claude','kaos','kaos-2']){
    const jobs=runs.trials.filter(r=>runs.groups[id].jobs.includes(r.job));
    const tokens=jobs.reduce((sum,r)=>sum+r.input_tokens+r.output_tokens,0);
    const cents=jobs.reduce((sum,r)=>sum+r.list_usd,0)*100;
    assert.ok(records.includes(tokens.toLocaleString('en-US')+'</td><td class="n">'+cents.toFixed(2)+'¢'));
  }
});
test('the leaderboard percentages match completed runs for each harness and model',()=>{
  const home=read('index.html');
  const data=JSON.parse(read('assets/retention-extended.json'));
  const cases=JSON.parse(read('assets/retention-projects.json'));
  assert.equal(Object.keys(cases).length,12);
  assert.equal(data.length,252);
  const arms=['kaos-gpt','codex','kaos-sonnet','claude','kaos-qwen','openhands','opencode'];
  for(const arm of arms){
    const rows=data.filter(r=>r.arm===arm);
    const model=rows[0].model;
    assert.equal(rows.length,36);
    for(const phase of ['correction','branch','intact']){
      assert.deepEqual(rows.filter(r=>r.phase===phase).map(r=>r.name).sort(),Object.keys(cases).sort());
    }
    for(const phase of ['correction','branch']){
      const tasks=rows.filter(r=>phase==='correction'?r.phase===phase:r.phase!=='correction');
      const n=tasks.filter(r=>['end_turn','exit 0'].includes(r.completion)&&r.grade.behavior&&r.grade.suite).length;
      const key=[model,arm.split('-')[0],phase].join('-');
      const parts=home.split('href="retention.html#compare='+key+'"');
      assert.equal(parts.length,2,key);
      assert.equal(parts[1].split('>')[1].split('<')[0],Number((n/tasks.length*100).toFixed(1))+'%',key);
    }
  }
});
