// Uses the same local, disposable two-file project as the overview timing test.
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const path=require('node:path');
const [url,folder]=process.argv.slice(2);
(async()=>{
  const browser=await chromium.launch(process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN}:{channel:'chrome'});
  try{
    const p=await browser.newPage({viewport:{width:1280,height:850},reducedMotion:'reduce'});
    const b=name=>p.getByRole('button',{name,exact:true}).first();
    const body=p.locator('#fx-body'),panel=p.locator('dialog.fx-review');
    const errors=[],requests=[];
    const shot=name=>p.screenshot({path:path.join(folder,name+'.png')});
    p.setDefaultTimeout(6000);
    p.on('pageerror',e=>errors.push(e.message));
    p.on('request',r=>{if(r.url().endsWith('/api/desk/factory'))requests.push(r.postDataJSON().action);});
    await p.goto(url);
    await b('Invite reviewer').waitFor();
    await b('Review changes').click();
    await b('Share build').waitFor();
    await p.locator('#cwd').evaluate(n=>n.value='/wrong-project');
    requests.length=0;
    await b('Project overview').click();
    await b('Invite reviewer').waitFor();
    assert.deepEqual(requests,['project_overview']);
    assert.match(await body.innerText(),/Signal watch/);
    assert.equal(await body.getByLabel('Project message').count(),1);
    assert.equal(await body.locator('input:visible,select:visible').count(),1);
    await body.getByText('Usage and checks',{exact:true}).click();
    await body.getByText('Verified builds',{exact:true}).waitFor();
    for(const width of [390,720,1280]){
      await p.setViewportSize({width,height:850});
      assert(await body.evaluate(n=>n.scrollWidth<=n.clientWidth+1),'Overflow '+width);
      if(width===390){
        await body.getByText('Usage and checks',{exact:true}).click();
        await shot('narrow');
      }
    }
    await shot('overview');
    await b('Review changes').click();
    await body.locator('.fx-diff').waitFor();
    assert.match(await body.locator('.fx-diff').innerText(),/events.py/);
    await shot('changes');
    await b('Project overview').click();
    await b('Invite reviewer').click();
    await panel.getByRole('button',{name:'Create invitation'}).waitFor();
    assert.equal(await panel.getByLabel('Device access').inputValue(),'review');
    assert.equal(await panel.getByLabel('Connection').inputValue(),'direct');
    assert.equal(await panel.locator('[readonly]').count(),0);
    await panel.locator('button:enabled',{hasText:'Create invitation'}).waitFor();
    await shot('invite');
    await panel.getByRole('button',{name:'Create invitation'}).click();
    await panel.getByText('This computer only',{exact:true}).waitFor();
    assert.match(await panel.getByLabel('This computer only').inputValue(),/^http:\/\/127\.0\.0\.1:\d+\/#./);
    await b('End review').click();
    await panel.waitFor({state:'detached'});
    await b('Phone & messaging').click();
    await p.locator('#phone-content').getByText(/Signal watch/).waitFor();
    await p.locator('#phone-close').click();
    await b('Join a review').click();
    await b('Connect to review').waitFor();
    await b('‹ Project overview').click();
    await b('Remote builds').click();
    await body.getByText('Set up this computer',{exact:true}).click();
    await b('Enable project').waitFor();
    await shot('remote');
    assert.equal(await b('Enable project').isEnabled(),true);
    assert.equal(requests.includes('station_enable'),false);
    await b('‹ Project overview').click();
    await b('Invite reviewer').waitFor();
    await p.route('**/api/desk/pick-folder',route=>route.fulfill({json:{path:folder}}));
    await b('Change folder').click();
    await b('Start a build').waitFor();
    assert.equal(await body.getByRole('button',{name:'Invite reviewer'}).count(),0);
    await b('Start a build').click();
    await body.getByLabel('Project request').waitFor();
    assert.deepEqual(errors,[]);
    assert.equal(requests.some(x=>['apply','start','simple','station_register','station_enable'].includes(x)),false);
    console.log('Project, diff, review, phone, SSH, opt-in setup, folder switch and new build passed.');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
