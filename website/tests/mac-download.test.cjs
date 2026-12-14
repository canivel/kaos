const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const read = name => fs.readFileSync(path.join(__dirname, '..',name),'utf8');
const context = vm.createContext({});
vm.runInContext(read('mac-download.js'), context);
const mac = {platform:'MacIntel',userAgent:'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'};
const browser = architecture => ({...mac,userAgentData:{
  platform:'macOS',getHighEntropyValues:async()=>({architecture})}});
const pick = (nav, video='') => context.macInstaller(nav,()=>video);

test('explicit Mac architecture hints and translated browsers',async()=>{
  assert.equal(await pick(browser('arm')), 'arm64');
  assert.equal(await pick(browser('x86')), 'x86_64');
  assert.equal(await pick(browser('x86'),'ANGLE (Apple, Apple M4 Pro, Metal)'), 'arm64');
});
test('MacIntel and Intel Mac OS X by themselves never identify the chip',async()=>{
  assert.equal(await pick(mac),null);
  assert.equal(await pick(mac,'Apple M2 Max'),'arm64');
  assert.equal(await pick(mac,'Apple GPU'),'arm64');
  assert.equal(await pick(mac,'Intel(R) Iris(TM) Plus Graphics'),'x86_64');
  assert.equal(await pick(mac,'AMD Radeon Pro 5500M'),'x86_64');
  assert.equal(await pick(mac,'Apple Inc.'),null);
  assert.equal(await pick(mac,'ANGLE (Google, Vulkan SwiftShader)'),null);
});
test('restricted browser, iPad and other operating systems',async()=>{
  const blocked=browser('');blocked.userAgentData.getHighEntropyValues=async()=>{throw Error('blocked')};
  assert.equal(await context.macInstaller(blocked,()=>{throw Error('disabled')}),null);
  assert.equal(await pick({...mac,maxTouchPoints:5},'Apple GPU'),null);
  assert.equal(await pick({...mac,userAgent:'iPhone'},'Apple M1'),null);
  assert.equal(await pick({platform:'Win32'},'Intel Iris'),null);
  assert.equal(await pick({platform:'Linux x86_64'},'AMD Radeon Pro'),null);
});
test('static links are correct with scripts disabled and no detection starts a download',()=>{
  const html=read('download.html');
  for (const arch of ['arm64','x86_64']) {
    assert(html.includes('data-chip="'+arch+'" href="https://github.com/canivel/kaos/releases/latest/download/KAOS-macos-'+arch+'.dmg"'));
  }
  assert.doesNotMatch(read('mac-download.js'),/\.click\(|location\s*=|localStorage|sendBeacon|fetch\(/);
});
