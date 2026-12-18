const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const read = file => fs.readFileSync(path.join(__dirname,'..',file),'utf8');

test('the developer quick start supplies public commands without embedding a worker plan', () => {
  const page = read('developers.html');
  for (const command of ['kaos models ls', 'kaos factory simple --help', 'kaos serve --transport stdio']) {
    assert(page.includes(command));
  }
  assert.doesNotMatch(page, /"assignments"|auto_route|qualifying trials/);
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

test('the published site keeps implementation details out of copy and client assets', () => {
  const excluded = read('.vercelignore').split('\n');
  for (const file of ['assets/*.json','assets/*.vtt','assets/tutorials/*.vtt','assets/factory/','tests']) {
    assert.ok(excluded.includes(file),file);
  }
  for (const file of ['index.html','docs.html','developers.html','site.js','guides.js',
      ...['guides','learn'].flatMap(dir=>fs.readdirSync(path.join(__dirname,'..',dir)).map(f=>dir+'/'+f))]) {
    assert.doesNotMatch(read(file), /passes \+ 1|three consecutive measured|fail twice on the original|lead by at least 0\.15|two qualifying trials|assets\/[^"']+\.json/i, file);
  }
  const home=read('index.html');
  assert.equal(home.match(/<table\b/g).length,1);
  for(const id of ['factory','how','team','agents']) {
    assert(home.includes('<a href="#'+id+'">'));
    assert(home.includes('<section id="'+id+'"'));
  }
});
