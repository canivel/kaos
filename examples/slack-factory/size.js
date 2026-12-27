import assert from 'node:assert/strict';
import {undo} from './board.js';
const cards = [{author:'Mia'}, {author:'Mia'}, {author:'Leo'}];
assert.equal(undo(cards, 'Mia').length, 2);
