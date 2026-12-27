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
   p.setDefaultTimeout(10000);
   await p.goto(process.argv[2]);
   await body.getByLabel('Project request').fill('Trim extra spaces in the palette preview labels.');
   await b('Goals & review').click();
   await dialog.getByLabel('Business goals').fill('Improve readability');
   const allow=dialog.getByRole('checkbox',{name:/Apply verified/});
   assert(!await allow.isChecked());
   await allow.check();
   await b('Save for this project').click();
   const override=body.getByRole('checkbox',{name:/Require my approval/});
   await override.check();
   await body.getByText(/You approve all changes/).waitFor();
   await override.uncheck();
   await body.getByText(/Verified low-risk fixes apply locally/).waitFor();
   await b('Plan and build →').click();
   await body.getByText('Applied automatically',{exact:true}).waitFor({timeout:30000});
   await body.getByText(/Suggested KPI/).waitFor();
   await b('Project overview').click();
   await body.getByText('Automatic review & routine fixes',{exact:true}).waitFor();
   await shot('automatic');
   await b('Goals & review').click();
   await b('Use suggestions').click();
   assert.equal(await dialog.getByLabel('Business goals').inputValue(),'Improve readability');
   assert.equal(await dialog.getByLabel('Key metrics').inputValue(),'Labels with extra spaces (%)');
   await dialog.getByLabel('Always ask for these files').fill('exports/');
   await shot('policy');
   await p.setViewportSize({width:390,height:850});
   assert(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
   await allow.uncheck();
   await b('Save for this project').click();
   await body.getByText('Ask before applying',{exact:true}).waitFor();
   await shot('narrow');
   await p.reload();
   await b('Goals & review').click();
   assert(!await allow.isChecked());
   assert.equal(await dialog.getByLabel('Always ask for these files').inputValue(),'exports/');
   assert.deepEqual(errors,[]);
   console.log('Simple review, automatic application, manual override, saved goals, KPI adoption, narrow layout passed.');
 }catch(e){
   console.log((await body.innerText()).slice(0,620),errors);
   throw e;
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
