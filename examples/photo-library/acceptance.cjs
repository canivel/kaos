const Library = require('./library.cjs');
const assert = require('node:assert/strict');
const name = process.argv[2];
if (!['album', 'camera'].includes(name)) throw new Error('Choose album or camera.');
const add = require('./'+name+'.cjs');
const library = new Library();
for (const id of ['first', 'second', 'first']) {
  assert.equal(add(library,{id}),id);
}
assert.deepEqual(library.assets.map(p => p.id),['first','second']);
console.log(name+' imported two photos from three deliveries.');
