const {chromium}=require('playwright-core'), assert=require('node:assert/strict');
const [url,target]=process.argv.slice(2);
(async()=>{
  const b=await chromium.launch({channel:'chrome',headless:true});
  try{
    const p=await b.newPage({viewport:{width:1320,height:890},reducedMotion:'reduce'});
    const errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    p.setDefaultTimeout(18000);
    await p.goto(url);
    const panel=p.locator('.fx-stage');
    await panel.waitFor();
    const click=name=>panel.getByRole('button',{name,exact:true}).click();
    await panel.getByRole('button').first().click();
    await panel.locator('.fx-block,.fx-phone img,iframe,.fx-results').first().waitFor({timeout:350000});
    assert.equal(await panel.locator('.fx-block').count(),0,await panel.innerText());
    if(target==='python-web'){
      const app=panel.frameLocator('iframe');
      await app.getByText('3 active accounts').waitFor();
      await app.getByText('Activate trial').click();
      await app.getByText('4 active accounts').waitFor();
      await app.getByText('Activated').waitFor();
    }else if(['python','forecast'].includes(target)){
      const table=panel.locator('tbody');
      const before=await table.innerText();
      const value=panel.locator('input').first();
      await value.fill('42');
      await click('Run again');
      await panel.locator('.fx-results').waitFor();
      assert.notEqual(await table.innerText(),before);
      if(target==='python') assert.equal(await table.innerText(),'84');
      else assert.equal(await table.locator('tr').count(),24);
    }else{
      await click('Refresh screenshot');
      await panel.locator('img').waitFor();
      assert(await panel.locator('img').evaluate(async el=>{await el.decode();return el.naturalWidth>300}));
    }
    await panel.evaluate(n=>n.scrollIntoView({block:'center'}));
    if(process.env.KAOS_SHOTS)await p.screenshot({path:process.env.KAOS_SHOTS+'/'+target+'.png'});
    await click('Stop preview');
    await panel.getByText('Stop preview',{exact:true}).waitFor({state:'hidden'});
    await panel.getByRole('button').first().waitFor({timeout:60000});
    assert.equal(await panel.locator('.fx-block').count(),0);
    assert.deepEqual(errors,[]);
    console.log(target,'passed');
  }finally{await b.close()}
})().catch(e=>{console.error(e);process.exit(1)})
