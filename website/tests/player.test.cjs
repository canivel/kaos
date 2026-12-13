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

test('the home comparison links every follow-up and counts verified submissions',()=>{
  const home=read('index.html');
  assert.ok(home.indexOf('id="benchmarks"') < home.indexOf('id="how"'));
  const groups=[
    ['followup',['KAOS 3.4.1','KAOS Sonnet','Claude Code'],['invoice','labels','calendar','playlist']],
    ['gpt',['Kaos GPT','Codex CLI'],['invoice','labels','calendar','playlist']],
    ['results',['KAOS Qwen','OpenHands SDK','OpenCode'],['delivery','backoff']]
  ];
  const chart=home.slice(home.indexOf('<figure class="recovery card"'),home.indexOf('id="how"'));
  let index=0, links=0;
  for(const [file,arms,tasks] of groups){
    const source=JSON.parse(read('assets/retention-'+file+'.json'));
    for(const arm of arms){
      let total=0;
      const row=chart.split('<div class="result-row">').find(r=>r.includes('#run='+index+'-'));
      assert.ok(row,arm);
      for(const phase of ['branch','intact'])for(const task of tasks){
        const matches=source.filter(r=>r.arm===arm&&r.name===task&&r.phase===phase);
        assert.equal(matches.length,1);
        const r=matches[0];
        const ok=['exit 0','end_turn','merged'].includes(r.completion)&&r.grade.behavior&&r.grade.suite;
        if(ok)total++;
        const link='retention.html#run='+index+'-'+task+'-'+phase;
        assert.ok(row.includes('href="'+link+'" class="'+(ok?'recovered':'missed')+'"'),link);
        links++;
      }
      assert.ok(row.includes('<strong>'+total+'/'+(tasks.length*2)+'</strong>'),arm);
      index++;
    }
  }
  assert.equal(chart.match(/href="retention.html#run=/g).length,links);
});
