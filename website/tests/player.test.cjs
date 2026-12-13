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
  for(const name of ['fixtures','results','fresh','followup','gpt']){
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
    assert.equal(panels[i].match(/<tr data-values=/g).length,i<2?7:2);
  }
  assert.ok(panels[0].includes('data-values="75 3 3"'));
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
test('each result links to its original run and matches the verified outcome',()=>{
  const home=read('index.html');
  const groups=[
    ['followup',['KAOS 3.4.1','KAOS Sonnet','Claude Code']],
    ['gpt',['Kaos GPT','Codex CLI']],
    ['results',['KAOS Qwen','OpenHands SDK','OpenCode']]
  ];
  let index=0, links=0;
  for(const [file,arms] of groups){
    const source=JSON.parse(read('assets/retention-'+file+'.json'));
    for(const arm of arms){
      // The earlier Kaos release stays in the archive, with its original link ID.
      if(index===1){index++;continue;}
      for(const r of source.filter(r=>r.arm===arm)){
        const ok=['exit 0','end_turn','merged'].includes(r.completion)&&r.grade.behavior&&r.grade.suite;
        const id='retention.html#run='+index+'-'+r.name+'-'+r.phase;
        const anchor=home.split('href="'+id+'"');
        assert.equal(anchor.length,2,id);
        assert.ok(anchor[1].split('>')[0].includes('class="'+(ok?'pass':'miss')+'"'),id);
        links++;
      }
      index++;
    }
  }
  assert.equal(links,66);
  assert.equal(home.match(/href="retention.html#run=/g).length,links);
});
