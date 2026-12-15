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
    await draft('');
    await show('npm test');
    await show('npm run test:integration');
    const approve=body.locator('.fx-aside .fx-consent input[type=checkbox]').last();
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
    await click('Data Science');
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
    await click('Build with specialists');
    await show('Use General');
    const chain = body.locator('.fx-chain');
    assert.equal(await chain.locator('strong').count(),4);
    assert.match(await chain.innerText(),/After 2 \+ 3/);
    assert.equal(await body.getByText('Data Science team',{exact:true}).isVisible(),false);
    await approve.check();
    await click('Try verified drafts');
    await show('science/2');
    assert(!await approve.isChecked());
    await approve.check();
    await body.getByLabel('Worker 2 assignment').fill('Edit only model.py. Fit the baseline.');
    assert(!await approve.isChecked());
    await send('skip final test');
    await show('This build needs an independent acceptance test.');
    await click('Use General');
    await show('Data Science team');
    assert.equal(await chain.count(),0);
    assert.match(await body.getByLabel('Worker 2 assignment').inputValue(),/baseline/);
    await click('Project agents and local pool');
    await show('No shared teams on this device.');
    await click('Create agents from assignments');
    await show('features.py developer');
    assert.equal(await chain.locator('strong').count(),4);
    assert(!await approve.isChecked());
    assert(!actions.some(a=>['plan','start','schedule','apply','scenario'].includes(a)));
    assert.deepEqual(errors,[]);
    console.log('Passed chat edits, consent reset, immediate reopen, July rejection, full run, narrow layout and stop.');
  } finally {
    await browser.close();
  }
}
run(process.argv[2]).catch(e=>{console.error(e);process.exitCode=1;});
