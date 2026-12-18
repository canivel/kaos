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
    assert.deepEqual(errors,[]);
    console.log('Team jobs, pending rules, interruption, budget and all three widths passed.');
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
