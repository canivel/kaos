// Synthetic clipboard events stay in this page. Never overwrite the system clipboard.
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const [url,simple]=process.argv.slice(2);
async function exercise(){
  assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/desk$/);
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    const width=simple==='1'?960:1340;
    const page=await browser.newPage({viewport:{width,height:720},reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.setDefaultTimeout(6500);
    await page.addInitScript(()=>{
      Object.defineProperty(navigator,'clipboard',{value:{
        writeText:async text=>{window.copied=text},
        write:async items=>{window.copied=(await items[0].getType('image/png')).type}
      }});
    });
    const byName=(scope,name)=>scope.getByRole('button',{name,exact:true});
    const copied=text=>page.waitForFunction(v=>window.copied===v,text);
    const first=page.locator('#first'),input=page.locator('#input');
    const answer=page.locator('.msg:not(.user)').last(), user=page.locator('.msg.user').first();
    const ready=async text=>{
      await page.getByText(text,{exact:true}).first().waitFor();
      await page.waitForFunction(()=>typeof cur!=='undefined' && cur && !cur.busy);
    };
    await page.goto(url);
    await page.waitForFunction(()=>document.getElementById('cwd').value.endsWith('Project'));
    await first.evaluate(input=>{
      const data=new DataTransfer();
      const png=atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=');
      data.items.add(new File(['vault-illustration'],'note.txt',{type:'text/plain'}));
      data.items.add(new File([Uint8Array.from(png,c=>c.charCodeAt(0))],'chart.png',{type:'image/png'}));
      input.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));
    });
    await byName(page,'note.txt').click();await copied('vault-illustration');
    await byName(page,'chart.png').click();await copied('image/png');
    await first.fill('Read the chart');await first.press('Enter');await ready('Open the chart.');
    const original=await page.evaluate(()=>cur.id);
    await byName(user,'Copy').focus();await page.keyboard.press('Enter');await copied('Read the chart');
    if (process.env.KAOS_SHOTS) await page.screenshot({path:process.env.KAOS_SHOTS+'/chat'+width+'.png'});
    const panel=page.locator('#panel'), toggle=page.locator('#h-panel');
    if (width>1000) {
      assert(await panel.isVisible());
      await page.setViewportSize({width:960,height:720});
    }
    await panel.waitFor({state:'hidden'});
    await toggle.focus();await page.keyboard.press('Enter');
    await panel.waitFor();
    assert.equal(await toggle.getAttribute('aria-expanded'),'true');
    await page.keyboard.press('Escape');await panel.waitFor({state:'hidden'});
    assert.equal(await toggle.getAttribute('aria-expanded'),'false');
    assert(await toggle.evaluate(e=>document.activeElement===e));
    if (width>1000) {
      await page.setViewportSize({width,height:720});await toggle.click();await panel.waitFor();
    }
    await byName(answer,'Copy code').click();
    assert.equal((await page.evaluate(()=>window.copied)).trim(),'chart.show()');
    await byName(answer,'Share').click();
    const field=page.getByLabel('Text to share');
    assert.match(await field.inputValue(),/Open the chart/);
    await field.fill('Public extract');await byName(page,'Copy text').click();await copied('Public extract');
    await user.locator('.b').evaluate(node=>{
      const range=document.createRange();range.setStart(node.firstChild,9);range.setEnd(node.firstChild,14);
      getSelection().removeAllRanges();getSelection().addRange(range);
    });
    await byName(user,'Quote').click();assert.equal((await input.inputValue()).trim(),'> chart');
    await input.fill('Keep this draft');
    await byName(user,'Edit').click();assert.equal(await input.inputValue(),'Read the chart');
    await input.press('Escape');assert.equal(await input.inputValue(),'Keep this draft');
    await byName(user,'Edit').click();await input.fill('Draw another chart');await input.press('Enter');
    await ready('New chart.');assert.notEqual(await page.evaluate(()=>cur.id),original);
    await byName(answer,'Fork').click();await input.fill('More detail');await input.press('Enter');
    await ready('Chart details.');
    await page.goto(url+'#c='+original);await page.reload();await ready('Open the chart.');
    assert.equal((await user.locator('.b').innerText()).trim(),'Read the chart');
    assert.equal(await page.locator('.msg.user').count(),1);
    await page.goto(url+'#c='+original+'&tab=agents');await page.reload();
    await ready('Open the chart.');await panel.waitFor();
    await page.goto(url+'#tab=connectors');await page.reload();
    const add=page.locator('#add-custom-mcp');await add.waitFor();
    const rect=await add.boundingBox();
    assert(rect.y>=0 && rect.y+rect.height<=720);
    await add.click();await byName(page,'Add and connect').waitFor();
    assert.deepEqual(errors,[]);
    console.log({width,selection:true,copy:true,share:true,fork:true,edit:true,paste:true,connectorTop:rect.y});
  } finally {await browser.close()}
}
exercise().catch(e=>{console.error(e);process.exitCode=1});
