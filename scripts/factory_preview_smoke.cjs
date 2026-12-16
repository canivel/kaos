// Run from factory_preview_smoke.py with playwright-core on NODE_PATH and Chrome installed.
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');

async function run(url) {
  assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/desk$/);
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1100,height:800},reducedMotion:'reduce'});
    page.setDefaultTimeout(12000);
    const errors=[], actions=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{
      if(r.url().endsWith('/factory'))actions.push(r.postDataJSON().action);
    });
    const body=page.locator('#fx-body');
    const show=text=>body.getByText(text,{exact:true}).first().waitFor();
    const click=text=>page.locator('#factory').getByText(text,{exact:true}).first().click();
    const draft=async text=>{
      await page.locator('#first').fill('/factory checks '+text);
      await page.locator('#first').press('Enter');
    };
    const send=async text=>{
      const input=page.getByLabel('Change the verification plan');
      await input.fill(text);
      await input.press('Enter');
    };
    await page.goto(url);
    await page.waitForFunction(()=>document.getElementById('cwd').value.endsWith('Cart'));
    await page.evaluate(()=>document.getElementById('factory-home').click());
    await show('What should we build?');
    const request=body.getByLabel('Project request');
    assert(await body.getByLabel(/Preview supported projects/).isChecked());
    await request.fill('Build a recipe book');
    await click('Advanced');
    assert.equal(await body.getByPlaceholder('What should work when this build is done?').inputValue(),'Build a recipe book');
    await click('Simple');
    assert.equal(await request.inputValue(),'Build a recipe book');
    assert.doesNotMatch(await body.innerText(),/Data Science|Assignment|Run limits/);
    await page.click('#fx-close');
    // Reopening a draft restores its previous commands before the project scan replies.
    let resumeScan;
    const hold=new Promise(resolve=>{resumeScan=resolve;});
    const inspecting=page.waitForRequest(r=>r.url().endsWith('/factory')&&r.postDataJSON()?.action==='inspect');
    const pauseScan=async route=>{
      if(route.request().postDataJSON()?.action==='inspect')await hold;
      await route.continue();
    };
    await page.route('**/factory',pauseScan);
    await draft('');
    await inspecting;
    const edit=page.getByLabel('Change the verification plan');
    await edit.waitFor();
    try {
      assert(await edit.isDisabled(), 'Wait for project checks before accepting edits');
      assert(await body.getByLabel(/Allow automatic edits and shell commands/).isDisabled());
    } finally {resumeScan();}
    await page.locator('input[aria-label="Change the verification plan"]:enabled').waitFor();
    await page.unroute('**/factory',pauseScan);
    await show('npm test');
    await show('npm run test:integration');
    assert(!await body.getByLabel(/Preview supported projects/).isChecked());
    const approve=body.getByLabel(/Allow automatic edits and shell commands/);
    await approve.check();
    await send('run in 30 minutes');
    await show('In 30 min after approval');
    assert(!await approve.isChecked());
    await send('Use lint as final');
    await show('npm run lint');
    await send('run an unknown command');
    await body.getByText(/No changes made/).waitFor();
    await page.click('#fx-close');
    await draft('every 2 hours for 3 runs');
    await show('In 120 min after approval · 3 runs, 120 min apart');
    await show('npm run lint');
    await send('reset');
    await show('npm run test:integration');
    await show('After approval');
    await send('click #submit then expect #status to say "Saved"');
    await show('index.html · Click #submit → #status shows “Saved”');
    assert(!actions.some(a=>['plan','start','schedule','apply','scenario'].includes(a)));
    assert.doesNotMatch(await page.locator('#factory').innerText(), /Data Science|demand\.csv|UCI example/);
    const goal=body.getByPlaceholder('What should work when this build is done?');
    await click('Patterns');
    await click('Create pattern');
    await body.getByLabel('Pattern name').fill('Retry delivery');
    await body.getByLabel('Suggest for these phrases · optional').fill('webhooks');
    await body.getByLabel('Step 1',{exact:true}).fill('Record {{goal}}');
    await click('Add step');
    await body.getByLabel('Step 2',{exact:true}).fill('Handle updates.');
    await body.locator('.fx-steps').getByLabel('After 1').check();
    await click('Save pattern');
    await show('Use pattern');
    await click('Close');
    await goal.fill('New webhooks');
    await show('Review suggestion');
    await approve.check();
    await click('Review suggestion');
    await click('Use pattern');
    await body.getByLabel('Worker 2 assignment').waitFor();
    assert(!await approve.isChecked());
    assert.equal(await body.getByLabel('Worker 1 assignment').inputValue(),'Record New webhooks');
    assert(await body.locator('.fx-assignments').getByLabel('After 1').isChecked());
    await click('Save as pattern');
    assert.equal(await body.getByLabel('Step 1',{exact:true}).inputValue(),'Record {{goal}}');
    await click('Cancel');
    await click('Patterns');
    await click('Retry delivery');
    await click('Edit pattern');
    await body.getByLabel('Pattern name').fill('Revised template');
    await click('Save pattern');
    await show('Revised template');
    page.once('dialog',d=>d.accept());
    await click('Delete');
    await show('Data Science');
    assert.equal(await body.locator('.fx-patterns .pattern-name').count(),5);
    await click('Data Science');
    await click('Try UCI example');
    await click('Try July data');
    await show('Main example');
    await click('Run forecast');
    await show('Blocked');
    await show('Evening error increased. Keep last week’s forecast.');
    await click('Main example');
    await click('Step through');
    await click('Next stage →');
    await click('Run remaining');
    await show('New forecast');
    await page.locator('.dsstep').nth(5).click();
    await show('0.440 kW');
    await show('1884');
    assert.doesNotMatch(await body.innerText(), /undefined/);
    await page.setViewportSize({width:980,height:640});
    assert(await page.locator('.fx-scroll').evaluate(el=>el.scrollWidth<=el.clientWidth));
    await click('New forecast');
    await click('Step through');
    await click('Stop');
    await show('New forecast');
    assert.doesNotMatch(await body.innerText(),/specialists|agent pool|evolution/i);
    assert(!actions.some(a=>['plan','start','schedule','apply','scenario'].includes(a)));
    assert.deepEqual(errors,[]);
    console.log('Passed chat edits, consent reset, immediate reopen, July rejection, full run, narrow layout and stop.');
  } finally {
    await browser.close();
  }
}
run(process.argv[2]).catch(e=>{console.error(e);process.exitCode=1;});
