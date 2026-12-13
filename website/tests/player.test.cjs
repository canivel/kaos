const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const read = file => fs.readFileSync(path.join(__dirname,'..',file),'utf8');
test('initial page contains no eager media or third-party players',()=>{
  const home=read('index.html');
  assert.doesNotMatch(home,/<iframe|<video[^>]*autoplay|<link[^>]+as="video"|<script[^>]+https:/i);
  const videos = home.match(/<video\b[^>]*>/g);
  assert.equal(videos.length,2);
  for(const video of videos)assert.match(video,/preload="none"/);
  assert.doesNotMatch(read('weave.js'),/\.play\(/);
});
test('each demo keeps two downloadable formats, captions and chapter navigation',()=>{
  const home=read('index.html');
  for(const name of ['arena','team']){
    assert.ok(home.includes('data-demo="'+name+'"'));
    for(const ext of ['.mp4','-mobile.mp4','.vtt','.jpg']){
      assert.ok(home.includes('assets/'+name+ext));
    }
  }
  assert.equal(home.match(/<button data-time=/g).length,10);
});
