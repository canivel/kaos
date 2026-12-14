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
    assert(page.includes('<video controls playsinline preload="none"'));
    assert(page.includes('<track kind="captions"'));
    const base = 'website/assets/tutorials/'+id;
    for (const ext of ['.webp','.mp4','.vtt']) {
      assert(page.includes('assets/tutorials/'+id+ext));
      assert(fs.statSync(path.join(root,base+ext)).size > 100);
    }
    const cues = read(base+'.vtt').trim().split(/\n\n/);
    assert.equal(cues.shift(),'WEBVTT');
    assert.equal(cues.length,steps.length);
    assert(steps.length >= 4 && duration > 10);
    for (const [i, step] of steps.entries()) {
      assert(cues[i].endsWith('\n'+step.text));
      assert(guide.includes(step.text));
      assert(step.time >= 0 && step.time < duration && (!i || step.time > steps[i-1].time));
    }
  }
  assert(read('website/docs.html').includes('all '+ids.size+' tutorials'));
});

test('tutorial links resolve locally and every recording is used', () => {
  const pages = ['tutorials',...lessons.map(l=>'learn/'+l.id)];
  for (const p of pages) {
    const name = 'website/'+p+'.html';
    for (const [,link] of read(name).matchAll(/(?:href|src|poster)="([^"]+)"/g)) {
      if (link.startsWith('#') || link.startsWith('https:')) continue;
      assert(fs.existsSync(path.resolve(root,path.dirname(name),link.split('#')[0])), name+' '+link);
    }
  }
  assert.equal(fs.readdirSync(path.join(root,'website/assets/tutorials')).filter(n=>n.endsWith('.mp4')).length,lessons.length);
});
