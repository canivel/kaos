// Run from permission_smoke.py with playwright-core on NODE_PATH.
const {chromium}=require('playwright-core'), assert=require('node:assert/strict');
async function run(url) {
  assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/desk$/);
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    const page=await browser.newPage({viewport:{width:980,height:640},reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.setDefaultTimeout(10000);
    await page.goto(url);
    await page.waitForFunction(()=>document.getElementById('cwd').value.endsWith('Project'));
    await page.fill('#first','Review the day-ahead forecast and run the tests.');
    await page.locator('#first').press('Enter');
    const panel=page.locator('#permission-dock');
    await panel.getByText('1 of 2 requests').waitFor();
    assert.match(await panel.innerText(),/python -m pytest/);
    assert(!await page.locator('.work').count());
    assert.match(await page.locator('#bar').innerText(),/Waiting for permission/);
    await page.locator('#new').click();
    await page.locator('.conv .ask-status:visible').first().click();
    await panel.getByText('1 of 2 requests').waitFor();
    await page.getByText('Review this request',{exact:true}).filter({visible:true}).click();
    await panel.getByText('2 of 2 requests').waitFor();
    await panel.getByText('model.py',{exact:true}).waitFor();
    await page.getByText('Review this request',{exact:true}).filter({visible:true}).click();
    await panel.getByText('1 of 2 requests').waitFor();
    await page.locator('#input').fill('Keep this draft');
    await page.evaluate(()=>{
      const log=document.getElementById('log');
      const long=document.createElement('div');
      long.style.height='3000px';
      document.getElementById('stream').prepend(long);
      log.scrollTop=0;
    });
    const deny=panel.getByText('Deny',{exact:true});
    const rect=await deny.boundingBox();
    assert(rect && rect.y>0 && rect.y+rect.height<640);
    await page.route('**/permission',r=>r.abort(),{times:1});
    await deny.click();
    await panel.getByText(/could not confirm/i).waitFor();
    assert(await deny.isEnabled());
    await deny.click();
    await panel.getByText('model.py',{exact:true}).waitFor();
    assert.equal(await page.locator('#input').inputValue(),'Keep this draft');
    await page.locator('#head').getByText('Simple',{exact:true}).click();
    await page.locator('#app.simple').waitFor();
    await panel.getByText('Review details').click();
    await panel.getByText('+offset = 168',{exact:true}).waitFor();
    if(process.env.KAOS_PERMISSION_SHOT)await page.screenshot({path:process.env.KAOS_PERMISSION_SHOT});
    await panel.getByText('Allow once',{exact:true}).click();
    await page.locator('#stream').getByText('Allowed once',{exact:true}).waitFor();
    await page.waitForFunction(()=>document.getElementById('sendbtn').title==='Send');
    assert(!await panel.locator('button').count());
    assert.deepEqual(errors,[]);
    console.log('Advanced, Simple, scrolled log, failure, retry, draft, deny and allow once passed.');
  } finally {await browser.close();}
}
run(process.argv[2]).catch(e=>{console.error(e);process.exitCode=1;});
