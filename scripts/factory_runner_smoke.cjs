const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1300,height:880},reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.setDefaultTimeout(7000);
    await page.goto(process.argv[2]);
    await page.locator('#factory .fx-queue-open').click();
    const cards=page.locator('.fx-team-card');
    const card=cards.first();
    const channels=cards.nth(1);
    await channels.getByText('Messaging',{exact:true}).waitFor();
    for(const name of ['Slack','Discord','Telegram','WhatsApp']){
      assert((await channels.innerText()).includes(name));
    }
    const text=await channels.innerText();
    assert(!text.includes('team:23')&&!text.includes('private sample'));
    assert(text.includes('1 awaiting a decision')&&text.includes('Review on the host by'));
    assert(text.includes('1 waiting')&&text.includes('1 uncertain'));
    assert(text.includes('Delivery unknown. Ask for a fresh status.'));
    await card.getByText('32 calls available').waitFor();
    for(const label of ['8 used','16 held','64 reserved']){
      await card.getByText(label,{exact:true}).waitFor();
    }
    assert.match(await card.innerText(),/Confirm runner usage/);
    assert.match(await card.innerText(),/One check update needs review/);
    for(const width of [1300,720,390]){
      await page.setViewportSize({width,height:880});
      await page.waitForTimeout(250);
      assert(await card.evaluate(e=>e.scrollWidth<=e.clientWidth+1),'card overflow '+width);
      assert(await channels.evaluate(e=>e.scrollWidth<=e.clientWidth+1),'message overflow '+width);
      if(process.env.KAOS_SHOTS)await page.screenshot({path:process.env.KAOS_SHOTS+'/team-'+width+'.png'});
    }
    await page.setViewportSize({width:1250,height:800});
    await page.locator('.fx-workspace-open').click();
    const button=name=>page.getByRole('button',{name,exact:true});
    const body=page.locator('#fx-body');
    await button('Start a build').waitFor();
    assert.equal(await body.locator('input,select,textarea').count(),0);
    assert.equal(await body.getByText(/SSH/).count(),0);
    await button('Join a review').click();
    await button('Connect to review').click();
    await body.getByText('Enter the SSH destination and review port.').waitFor();
    await button('‹ Project overview').click();
    await button('Remote builds').click();
    await body.getByText('Accept builds here').waitFor();
    await button('‹ Project overview').click();
    if(process.env.KAOS_SHOTS)await page.screenshot({path:process.env.KAOS_SHOTS+'/workspace.png'});
    page.on('dialog',d=>d.accept());
    await button('Remote builds').click();
    await page.getByText('Set up this computer',{exact:true}).click();
    await page.getByText('Detected from project files',{exact:true}).waitFor();
    for(const width of [1250,720,390]){
      await page.setViewportSize({width,height:880});
      const box=page.locator('#fx-body');
      assert(await box.evaluate(e=>e.scrollWidth<=e.clientWidth+1),'workspace overflow '+width);
    }
    await page.setViewportSize({width:1250,height:880});
    if(process.env.KAOS_SHOTS)await page.screenshot({path:process.env.KAOS_SHOTS+'/enable.png'});
    await page.getByRole('button',{name:'Enable project'}).click();
    await page.getByText('1 enabled',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Disable project'}).click();
    await page.getByText('0 enabled',{exact:true}).waitFor();
    await button('‹ Project overview').click();
    await button('Phone & messaging').first().click();
    await page.locator('#phone-pair[open]').waitFor();
    await page.locator('#phone-close').click();
    const setup=[];
    await page.route('**/api/desk/setup',route=>{
      const data=route.request().postDataJSON()||{};
      setup.push(data);
      return route.fulfill({json:data.signin?{interactive:true}:data.key?{result:{ok:true}}:
        {checks:[{key:'gh',name:'GitHub',found:false,install:{admin:false}}]}});
    });
    await page.evaluate(()=>{
      document.querySelector('#fx-body').replaceChildren(signInControl({label:'GitHub',family:'gh'},
        ()=>document.querySelector('#fx-body').textContent='Connected test account'));
    });
    await page.getByRole('button',{name:'Sign in to GitHub'}).click();
    await page.getByRole('button',{name:'Check connection'}).click();
    await page.getByText('Connected test account').waitFor();
    assert.deepEqual(setup,[{},{key:'gh'},{signin:'gh',approved:true}]);
    assert.deepEqual(errors,[]);
    console.log('Team jobs, pending rules, interruption, budget and all three widths passed.');
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
