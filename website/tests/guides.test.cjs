const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const read = file => fs.readFileSync(path.join(__dirname,'..',file),'utf8');

test('example preserves the bundled acceptance commands, tasks and dependencies', () => {
  const plan = JSON.parse(read('developers.html').match(/id="plan"[\s\S]*?<pre><code>([\s\S]*?)<\/code>/)[1]);
  const source = JSON.parse(read('../examples/festival/plan.json'));
  Object.assign(source.assignments[0],{auto_route:true,fallback:'alternate'});
  assert.deepEqual(plan,source);
});

test('guides are local, discoverable and linked to existing anchors', () => {
  const deploy = JSON.parse(read('vercel.json'));
  for (const dest of ['docs','developers']) {
    assert(!deploy.redirects.some(rule=>rule.source==='/'+dest));
    assert(read('sitemap.xml').includes('/'+dest+'</loc>'));
    const doc=read(dest+'.html');
    assert(doc.includes('src="guides.js"'));
    for (const page of ['index','download','evidence','docs','developers']) {
      const html=read(page+'.html');
      assert(html.includes('href="'+dest+'.html"'));
      for (const [,file,target] of html.matchAll(/href="(docs|developers)\.html#([\w-]+)"/g)) {
        if(file===dest)assert(doc.includes('id="'+target+'"'),target);
      }
    }
  }
  const docs=read('docs.html');
  const links=[...docs.matchAll(/href="#([\w-]+)"><span>/g)].map(m=>m[1]);
  assert.deepEqual(links,[...docs.matchAll(/<section id="([\w-]+)">/g)].map(m=>m[1]));
});
