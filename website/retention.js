async function getData(file) {
  const response = await fetch('assets/retention-' + file + '.json');
  if (!response.ok) throw new Error('Could not load ' + file);
  return response.json();
}
Promise.all([getData('results'), getData('fixtures')]).then(([rows, fixtures]) => {

const by=id=>document.getElementById(id);
function add(parent,tag,text,style=''){let e=document.createElement(tag);e.textContent=text;e.className=style;parent.append(e);return e}
const names={'KAOS baseline':['KAOS baseline','GPT → Sonnet'],'KAOS GPT to Sonnet':['KAOS candidate','GPT → Sonnet'],'KAOS Sonnet':['KAOS candidate','Sonnet'],'Claude Code':['Claude Code','Sonnet'],'KAOS Qwen':['KAOS candidate','Qwen'],'OpenHands SDK':['OpenHands SDK','Qwen'],'OpenCode':['OpenCode','Qwen']};
const ok=r=>r.grade.behavior&&r.grade.suite&&['exit 0','end_turn'].includes(r.completion);
for(let arm of new Set(rows.map(r=>r.arm))){
let [name,model]=names[arm];add(by('arm'),'option',name+' · '+model).value=arm;
let tr=add(by('scores'),'tr','');add(add(tr,'td',name),'small',model);
let sum=0;for(let phase of ['correction','branch','intact']){
let n=rows.filter(r=>r.arm===arm&&r.phase===phase&&ok(r)).length;add(tr,'td',n+'/2');if(phase!=='correction')sum+=n}
add(tr,'td',sum+'/4',sum===4?'pass':'')
}
function show(){
let r=rows.find(x=>x.arm===by('arm').value&&x.name===by('task').value&&x.phase===by('phase').value),g=r.grade;
let source=fixtures[r.name==='delivery'?'recipients':'retry'];by('prompt').textContent=r.prompt;by('before').textContent=source[r.phase==='correction'?4:5];
by('status').textContent=(r.completion==='timeout'?'Timed out at 300s':ok(r)?'Passed':'Failed')+'  ·  Behavior '+(g.behavior?'passed':'failed')+'  ·  Suite '+(g.suite?'passed':'failed');
by('status').className=ok(r)?'pass':'fail';
let a=r.checks||[], hit=a.find(e=>e.hit.length), recovered=a.find(e=>e.recovered.length);
by('checks').textContent=(recovered?'Replayed '+recovered.recovered.join(', ')+' in an isolated copy. ':'')+(hit?hit.problems.join(' ')+' ':'')+(g.protected?'The delivered tests rejected the fault and accepted the alternative.':g.rejected?'The delivered project did not pass all protection criteria.':'The delivered tests missed the injected fault.');
by('files').replaceChildren();for(let [name,body] of Object.entries(r.files)){let d=add(by('files'),'details','');d.open=name===source[2];add(d,'summary',name);add(d,'pre',body)}}
by('arm').value='KAOS GPT to Sonnet';document.querySelectorAll('select').forEach(e=>e.onchange=show);show();

}).catch(() => {
  document.querySelector('.lead').textContent = 'Could not load the archived submissions. Reload this page or use the protocol link below.';
});
