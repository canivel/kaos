const {chromium}=require('playwright-core'),assert=require('node:assert/strict');
(async()=>{
 const b=await chromium.launch({channel:'chrome',headless:true});
 try{
 const p=await b.newPage({viewport:{width:1320,height:890},reducedMotion:'reduce'});
 p.setDefaultTimeout(8600);
 const errors=[];p.on('pageerror',e=>errors.push(e.message));
 p.on('response',async r=>{if(r.url().endsWith('/factory')&&!r.ok())console.log('API',r.status(),(await r.text()).slice(-150));});
 const ui=p.locator('#factory'),body=p.locator('#fx-body');
 const click=name=>ui.getByRole('button',{name,exact:true}).click();
 const shot=async name=>{
    await p.waitForTimeout(380);
    assert(await body.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    if(process.env.KAOS_SHOTS)await p.screenshot({path:process.env.KAOS_SHOTS+'/'+name+'.png'});
 };
 await p.goto(process.argv[2]);
 const goal=body.getByLabel('Project request');
 const brief='Keep one sighting per species. Ignore spaces and capitalization when saving a bird.';
 await goal.fill(brief);
 const retry=body.getByRole('checkbox',{name:/Retry once/});
 assert(!await retry.isChecked());
 await click('Advanced');
 await body.getByPlaceholder('What should work when this build is done?').fill(brief);
 await body.getByLabel('Worker 1 assignment').fill('Edit only species.py. Clean up each species name.');
 await click('＋ Add worker');
 await body.getByLabel('Worker 2 assignment').fill('Edit only journal.py. Save each species once using the name from the first worker.');
 await body.getByRole('checkbox',{name:'After 1'}).check();
 await body.getByText('After 1',{exact:true}).scrollIntoViewIfNeeded();
 await shot('assign');
 await body.locator('summary').filter({hasText:/^Advanced$/}).first().click();
 await body.getByPlaceholder('e.g. npm test').fill('python3 -B smoke.py');
 await body.getByPlaceholder('Optional independent test command').fill('python3 -B acceptance.py');
 await body.getByPlaceholder('Optional independent test command').evaluate(e=>e.scrollIntoView({block:'center'}));
 await shot('checks');
 await retry.check();
 await body.getByRole('checkbox',{name:/Allow automatic edits/}).check();
 await shot('enable');
 await click('Start build →');
 await body.getByText('Retry passed verification',{exact:true}).waitFor({timeout:30000});
 await body.evaluate(e=>e.scrollTop=0);
 if(process.env.KAOS_SMOKE_MISSING_EXPORT==='1'){
   await body.getByText(/a missing export in Worker 2/).first().waitFor();
 }
 await shot('retry');
 await body.locator('summary').filter({hasText:/Build details/}).click();
 await body.getByText('Final acceptance passed',{exact:true}).last().evaluate(e=>e.scrollIntoView({block:'center'}));
 await shot('verified');
 await p.setViewportSize({width:390,height:844});
 await shot('small');
 assert.deepEqual(errors,[]);
 console.log('Independent acceptance, scoped retry, preserved prerequisite and narrow layout passed');
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exit(1)});
