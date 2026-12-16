const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.join(__dirname,'../..');
const read = p => fs.readFileSync(path.join(root,p),'utf8');
const lessons = JSON.parse(read('docs/tutorials/library.json'));

test('each guide has written steps, a result, a poster and a captioned recording', () => {
  const index = read('website/tutorials.html');
  const sitemap = read('website/sitemap.xml');
  const docs = read('docs/tutorials/README.md');
  const ids = new Set();
  const clips = JSON.parse(read("docs/tutorials/videos.json"));
  const all=Object.values(clips);
  assert.equal(all.length,lessons.length);
  assert.equal(new Set(all.map(c=>c.youtube)).size,all.filter(c=>c.start===0).length);
  const ends = new Map();
  for (const {id, title, steps, check, duration, ref} of lessons) {
    assert.match(id,/^[a-z-]+$/);
    assert(!ids.has(id));
    ids.add(id);
    const page = read('website/learn/'+id+'.html');
    const guide = read('docs/tutorials/'+id+'.md');
    assert(read('docs/'+ref).length);
    assert(index.includes('href="learn/'+id+'.html"'));
    assert(sitemap.includes('/learn/'+id+'</loc>'));
    assert(docs.includes(']('+id+'.md)'));
    assert(guide.includes(title) && guide.includes(check));
    const article = read('website/guides/'+id+'.html');
    const {youtube,start,video,end} = clips[id];
    assert.match(youtube,/^[A-Za-z0-9_-]{11}$/);
    assert.equal(start,ends.get(youtube)||0);
    // Standalone lessons start immediately. Chaptered uploads include an intro.
    const standalone=all.filter(c=>c.youtube===youtube).length===1;
    if(standalone) assert.equal(video,0);
    else assert(start<video);
    assert(video<end && end-video>=duration-0.1);
    ends.set(youtube,end);
    assert(read('website/docs.html').includes('href="guides/'+id+'.html"'));
    assert(sitemap.includes('/guides/'+id+'</loc>'));
    assert(page.includes('data-youtube="'+youtube+'" data-start="'+start+'" data-end="'+end+'"'));
    for (const text of [guide,article,page]) assert(text.includes('https://youtu.be/'+youtube+'?t='+start));
    for (const text of [article,page]) {
      assert.doesNotMatch(text,/<video|<iframe|\.mp4/);
      assert(text.includes('assets/tutorials/'+id+'.webp'));
    }
    const base = 'website/assets/tutorials/'+id;
    for (const name of [base+'.webp',base+'.vtt','media/tutorials/'+id+'.mp4']) {
      assert(fs.statSync(path.join(root,name)).size > 100);
    }
    const cues = read(base+'.vtt').trim().split(/\n\n/);
    assert.equal(cues.shift(),'WEBVTT');
    assert.equal(cues.length,steps.length);
    assert(steps.length >= 4 && duration > 10);
    for (const [i, step] of steps.entries()) {
      assert(cues[i].endsWith('\n'+step.text));
      assert(guide.includes(step.text));
      assert(article.includes('id="step-'+(i+1)+'"'));
      assert(page.includes('data-time="'+(video+Math.floor(step.time))+'"'));
      assert(step.time >= 0 && step.time < duration && (!i || step.time > steps[i-1].time));
    }
  }
  assert(read('website/docs.html').includes('all '+ids.size+' tutorials'));
});

test('tutorial links resolve locally and every recording is used', () => {
  const pages = ['tutorials',...lessons.flatMap(l=>['learn/'+l.id,'guides/'+l.id])];
  for (const p of pages) {
    const name = 'website/'+p+'.html';
    for (const [,link] of read(name).matchAll(/(?:href|src|poster)="([^"]+)"/g)) {
      if (link.startsWith('#') || link.startsWith('https:')) continue;
      assert(fs.existsSync(path.resolve(root,path.dirname(name),link.split('#')[0])), name+' '+link);
    }
  }
  assert.equal(fs.readdirSync(path.join(root,'media/tutorials')).filter(n=>n.endsWith('.mp4')).length,lessons.length);
});
