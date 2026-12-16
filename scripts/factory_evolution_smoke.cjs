const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');

(async () => {
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1320,height:890},reducedMotion:'reduce'});
    page.setDefaultTimeout(7000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('response',async r=>{
      if(r.status()!==400&&r.url().endsWith('/factory')&&!r.ok()&&r.request().postDataJSON().approved)
        console.log('API',r.status(),(await r.text()).slice(-150));
    });
    const dialog=page.locator('#evo'), factory=page.locator('#factory');
    const click=name=>dialog.getByRole('button',{name,exact:true}).click();
    const see=text=>dialog.getByText(text,{exact:true}).first().waitFor();
    const shot=async name=>{
      await page.waitForTimeout(230);
      assert(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1),name+' exceeds screen width');
      if(process.env.KAOS_SHOTS)await page.screenshot({path:process.env.KAOS_SHOTS+'/'+name+'.png'});
    };
    const open=()=>factory.getByRole('button',{name:'Specialist evolution',exact:true}).click();
    await page.goto(process.argv[2]);
    await open();
    await see('Observation history');
    // The same endpoint must reject writes without explicit desktop consent.
    const approval=await page.evaluate(async()=>{
      const cwd=document.querySelector('#evo .evo-folder summary').title;
      try {await api('factory',{action:'manage_evolution',change:'configure',cwd,mode:'auto',limit:4});}
      catch(err){return err.message;}
    });
    assert.match(approval,/Confirm/);
    await shot('specialists');
    await click('Controls');
    assert(await dialog.getByRole('radio',{name:'Off'}).isChecked());
    const limit=dialog.getByLabel('Daily evaluation limit');
    assert(await limit.isDisabled());
    await dialog.getByRole('radio',{name:'Review'}).check();
    await limit.fill('101');
    await click('Save controls');
    assert(await limit.evaluate(el=>!el.validity.valid));
    await limit.fill('8');
    await shot('controls');
    await click('Save controls');
    await see('Project controls saved · Review');
    await factory.getByText('Specialist evolution · Review · 8 of 8 evaluations left today').waitFor();
    await click('Specialists');
    const active=dialog.locator('.evo-inspector');
    assert.equal(await active.locator('.evo-record').count(),6);
    await see('Level 1');
    await active.locator('summary').first().click();
    await shot('score');
    await active.locator('summary').first().click();
    await click('Hide levels');
    assert.equal(await dialog.locator('.evo-badge').count(),0);
    await click('Show levels');
    await active.getByRole('button',{name:'Yes'}).first().click();
    await see('Marked helpful');
    await shot('helpful');
    await click('Withdraw');
    await see('Feedback withdrawn · Review');
    await active.getByRole('button',{name:'No',exact:true}).first().click();
    await see('Marked unhelpful');
    await click('Withdraw');
    await see('Feedback withdrawn · Review');
    await click('Freeze');
    await see('Frozen · Review');
    await shot('frozen');
    await click('Unfreeze');
    await see('Unfrozen · Review');
    page.once('dialog',d=>d.accept());
    await click('Retire');
    await see('Retired · Review');
    page.once('dialog',d=>d.accept());
    await click('Restore baseline');
    await see('Baseline restored · Review');
    await dialog.locator('.evo-pick').filter({hasText:'Species lookup'}).click();
    await see('Proposed correction');
    await see('names.canonical');
    await shot('candidate');
    page.once('dialog',d=>d.accept());
    await click('Promote version');
    await see('Active correction');
    await shot('promoted');
    page.once('dialog',d=>d.accept());
    await click('Restore baseline');
    await see('Baseline restored · Review');
    assert.equal(await dialog.getByText('Proposed correction').count(),0);
    await click('Activity');
    await see('Feedback withdrawn');
    await shot('activity');
    await click('Specialists');
    await dialog.locator('.evo-pick').filter({hasText:'Offline sync'}).click();
    await see('Rolled back');
    assert.equal(await active.getByRole('button',{name:'Yes'}).count(),0);
    await shot('rollback');
    await page.setViewportSize({width:390,height:844});
    await shot('narrow');
    await dialog.getByLabel('Project specialist').selectOption({index:0});
    await active.getByRole('heading',{name:'Observation history'}).waitFor();
    await shot('narrow-specialist');
    await click('Controls');
    await shot('narrow-controls');
    await page.setViewportSize({width:1320,height:890});
    await page.keyboard.press('Escape');
    await dialog.waitFor({state:'hidden'});
    assert(await factory.isVisible());
    // Advanced keeps the approved revision on each assignment. Intercept the
    // final submission locally, before a build could start or send model data.
    await factory.getByRole('button',{name:'Advanced',exact:true}).click();
    await factory.getByPlaceholder('What should work when this build is done?').fill('Normalize wildlife labels.');
    await factory.getByLabel('Worker 1 assignment').fill('Edit only labels.py. Normalize labels.');
    await factory.getByPlaceholder('e.g. npm test').fill('python -B smoke.py');
    await factory.getByPlaceholder('Optional independent test command').fill('python -B acceptance.py');
    await factory.getByLabel('Agent evolution').selectOption('review');
    await factory.getByText('Created',{exact:true}).waitFor();
    const consent=factory.getByLabel(/Allow automatic edits/);
    await consent.check();
    let submitted;
    const intercept=route=>{
      if(route.request().postDataJSON()?.action!=='start')return route.continue();
      submitted=route.request().postDataJSON();
      return route.fulfill({status:400,json:{error:'Intercepted before execution'}});
    };
    await page.route('**/factory',intercept);
    await factory.getByRole('button',{name:'Start build →'}).click();
    await factory.getByText('Intercepted before execution',{exact:true}).waitFor();
    await page.unroute('**/factory',intercept);
    assert.equal(submitted.assignments[0].evolution,'review');
    assert(Number.isInteger(submitted.assignments[0].evolution_revision));
    await open();
    await click('Controls');
    assert(await dialog.getByRole('radio',{name:'Review'}).isChecked());
    await dialog.getByRole('radio',{name:'Off'}).check();
    await click('Turn off for this project');
    await see('Project controls saved · Off');
    await click('Close specialist evolution');
    assert(!await consent.isChecked());
    await factory.getByRole('button',{name:'Exit factory'}).click();
    await page.locator('#settings').click();
    await page.getByRole('button',{name:'Specialist evolution  ›'}).click();
    await see('Current setting');
    assert(await dialog.getByRole('radio',{name:'Off'}).isChecked());
    await click('Close specialist evolution');
    assert.deepEqual(errors,[]);
    console.log('Local policy, feedback, level badges, freeze, retirement, restore, responsive layout and Settings passed');
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
