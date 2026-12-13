const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

let mic, button, note, speech;
const input = {
  value: '', focus(){}, addEventListener(){},
  dispatchEvent(e){assert.equal(e.type, 'input')},
  after(btn){button = btn},
  parentNode: {nextElementSibling: {append(el){note = el}}}
};
const ctx = {
  document: {addEventListener(){}},
  window: {addEventListener(){}, SpeechRecognition: class {start(){mic=this} stop(){this.onend()}}},
  navigator: {language:'en', mediaDevices:{getUserMedia:async()=>({getTracks:()=>[]})}},
  AudioContext: class {
    sampleRate = 16000;
    async resume(){}
    async close(){}
    createMediaStreamSource(){return {connect(){}}}
    createScriptProcessor(){return {connect(){}}}
  },
  fetch: async()=>({json:async()=>({text:speech})}),
  AbortController, Event, clearTimeout, setTimeout, confirm:()=>true, S:{offline_voice:false}, TOKEN:'test',
  $:()=>input, el:(_,attrs)=>({...attrs,classList:{add(){},remove(){}},setAttribute(){}})
};
const js = fs.readFileSync(path.join(__dirname,'../kaos/ui/static/voice.js'),'utf8');
vm.runInNewContext(js + '\nvoice.init()',ctx);

(async()=>{
  for(const [spoken,expected] of [
    ["I'll ask chaos to calculate latency.","I'll ask Kaos to calculate latency."],
    ['CHAOS, build a dashboard in KAOS.','Kaos, build a dashboard in Kaos.'],
    ['open chaos desktop and run chaos testing','open Kaos desktop and run chaos testing'],
    ['Chaos.','Kaos.'],
    ...['Chaos engineering', 'Run chaos tests', 'the chaos of a migration',
        'Read src/chaos.py and kaos.yaml', 'KAOS_HOME', 'use chaos-monkey', 'open chaos.example.com'].map(s=>[s,s])
  ]) {
    for(const offline of [false,true]){
      ctx.S.offline_voice = offline;
      input.value = 'Typed chaos';
      speech = spoken;
      await button.onclick();
      if (!offline) {
        mic.onresult({results:spoken.split(' ').map(transcript=>[{transcript}])});
        assert.equal(note.textContent,expected);
      }
      await button.onclick();
      await new Promise(resolve=>setImmediate(resolve));
      assert.equal(input.value,'Typed chaos '+expected);
      assert.equal(note.textContent,'Review before sending');
    }
  }
})().catch(error=>{console.error(error);process.exit(1)});
