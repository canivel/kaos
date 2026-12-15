const test = require('node:test');
const assert = require('node:assert/strict');
const Library = require('./library.cjs');

for (const name of ['album', 'camera']) {
  test(name+' keeps distinct photos', () => {
    const library = new Library();
    const add = require('./'+name+'.cjs');
    assert.equal(add(library,{id:'dawn'}),'dawn');
    assert.equal(add(library,{id:'dusk'}),'dusk');
    assert.equal(library.assets.length,2);
  });
}
