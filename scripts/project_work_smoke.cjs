const {chromium}=require('playwright-core'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch(process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN}:{channel:'chrome'});
 const p=await browser.newPage({viewport:{width:1280,height:900},reducedMotion:'reduce'});
 const b=name=>p.getByRole('button',{name,exact:true});
 const body=p.locator('#fx-body'), dialog=p.locator('dialog.fx-business');
 const errors=[];p.on('pageerror',e=>errors.push(e.message));
 const shot=async name=>{
   assert(await body.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
   if(process.env.KAOS_SHOTS)await p.screenshot({path:process.env.KAOS_SHOTS+'/'+name+'.png'});
 };
 try{
   p.setDefaultTimeout(14000);
   let confirmations=0;
   p.on('dialog',async d=>{
     if(d.message().includes('→ "Gold"') && ++confirmations===1)return d.dismiss();
     return d.accept();
   });
   const input=body.getByLabel('Project message',{exact:true});
   const send=async(text,action)=>{
     await input.fill(text); await b(action).click();
     await body.locator('.fx-thread strong').filter({hasText:text}).first().waitFor();
   };
   await p.goto(process.argv[2]);
   await b('Project conversation').click();
   await send('What needs my approval?','Check status');
   await p.reload();
   await input.waitFor();
   await send('Trim extra spaces in preview labels','Start work');
   await send('Clean up the project title','Start work');
   const label=body.locator('.fx-thread').filter({hasText:'Trim extra spaces'});
   const title=body.locator('.fx-thread').filter({hasText:'Clean up the project'});
   await body.locator('.fx-thread.running').nth(1).getByText('Follow work').waitFor();
   await title.getByText('Follow work').waitFor();
   await input.fill('What changed since yesterday?');
   await b('Ask Kaos').waitFor();
   await shot('parallel');
   await title.getByText('Stop',{exact:true}).click();
   await title.getByText('Edit request').waitFor();
   require('node:fs').writeFileSync(process.argv[3],'go');
   await label.getByText('Review changes').waitFor();
   assert.equal(await input.inputValue(),'What changed since yesterday?');
   await input.fill('');
   await label.getByText('Follow up').click();
   await send('Now trim the title as well','Send follow-up');
   await body.getByText(/Waiting for you to apply/).waitFor();
   await shot('linked');
   await p.setViewportSize({width:390,height:844});
   await shot('compact');
   await p.setViewportSize({width:1280,height:900});
   await body.locator('.fx-thread.attention').first().getByText('Review changes').click();
   await body.getByText(/→ "Gold"/).first().waitFor();
   await b('Apply 1 file').click();
   await b('Apply 1 file').click();
   assert.equal(confirmations,2);
   await body.getByText(/Applied locally|Patch applied|Edit and rerun/).first().waitFor();
   await b('Project overview').click();
   await body.locator('.fx-thread').filter({hasText:'Now trim the title'}).getByText('Review changes').waitFor();
   await body.locator('.fx-thread.applied').waitFor();
   await shot('results');
   assert.deepEqual(errors,[]);
   console.log('PASS');
 }catch(e){console.error(errors,(await body.innerText()).slice(0,900));throw e}
 finally{require('node:fs').writeFileSync(process.argv[3],'done');await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
