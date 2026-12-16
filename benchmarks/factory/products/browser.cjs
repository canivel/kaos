// Use a disposable browser. Only the temporary loopback preview is reachable.
const {chromium}=require('playwright-core'),assert=require('node:assert/strict');
(async()=>{
 const base=new URL(process.argv[2]);
 assert.equal(base.hostname,'127.0.0.1');
 const b=await chromium.launch({channel:'chrome',headless:true});
 try{
 const p=await b.newPage({viewport:{width:1000,height:700},serviceWorkers:'block'});
 await p.route('**/*',r=>new URL(r.request().url()).origin===base.origin?r.continue():r.abort());
 p.setDefaultTimeout(4500);
 const check=async (team,cents)=>{
   await p.goto(base+'?team='+team);
   assert.equal((await p.locator('#cost').innerText()).trim(),String(cents));
 };
 await check('Atlas',0);
 for(const [event,cents,expected] of [['id1',9,9],['id1',90,9],['id2',3,12]]){
   await p.locator('[name="event"]').fill(event);
   await p.locator('[name="cents"]').fill(String(cents));
   const ok=p.locator('[name="ok"]');
   if(await ok.evaluate(el=>el.tagName==='SELECT'))await ok.selectOption('1');
   else if(await ok.getAttribute('type')==='checkbox')await ok.check();
   else await ok.fill('1');
   await Promise.all([p.waitForNavigation({waitUntil:'load'}),p.waitForResponse(r=>r.request().method()==='POST'),p.locator('form').evaluate(f=>f.requestSubmit())]);
   await p.waitForLoadState();
   await check('Atlas',expected);
 }
 await p.reload();
 await check('Atlas',12);
 assert.equal((await p.locator('#per-success').innerText()).trim(),'6.00 cents');
 await p.screenshot({path:process.argv[3]});
 await check('Orbit',0);
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exit(1)});
