// Run via review_smoke.py. The Python fixture owns both the project and the database.
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');

async function run(url) {
  assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/desk#tab=factory&run=[A-Za-z0-9]+$/);
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
    const host = await browser.newPage({viewport:{width:1300,height:910}});
    const peer = await browser.newPage({viewport:{width:440,height:820}});
    for (const page of [host,peer]) page.setDefaultTimeout(15000);
    await host.goto(url);
    await host.waitForFunction(()=>typeof S!=='undefined' && S?.prefs);
    await host.getByRole('button',{name:'Pair a device'}).click();
    const panel = host.locator('.fx-review');
    assert.equal(await panel.getByLabel('Device access').inputValue(),'observe');
    await panel.getByLabel('Device access').selectOption('review');
    await panel.getByText('Create invitation').click();
    const code = await panel.locator('input[readonly]').inputValue();
    const port = (await panel.locator('code').first().innerText()).split(' ').pop();
    assert.match(port,/^\d{4,5}$/);
    await peer.goto('http://127.0.0.1:'+port+'/');
    await peer.locator('#code').fill(code);
    await peer.getByText('Request access').click();
    await peer.getByText('Waiting for the host').waitFor();
    assert.equal(await peer.locator('#proof').textContent(),'');
    const device = await peer.locator('#identity').textContent();
    assert.match(device,/^[a-f0-9]{16}$/);
    const protection=await peer.evaluate(async()=>({
      extractable:peer.privateKey.extractable, stores:localStorage.length+sessionStorage.length,
      databases:(await indexedDB.databases()).length, secret:'secret' in peer
    }));
    assert.deepEqual(protection,{extractable:false,stores:0,databases:0,secret:false});
    await panel.getByText(device).waitFor();
    host.once('dialog',d=>d.message().includes(device) ? d.accept() : d.dismiss());
    await panel.getByText('Confirm ID').click();
    await peer.getByText('Verification passed').waitFor();
    await peer.locator('summary').click();
    assert.match(await peer.locator('#proof').textContent(),/test_duplicate/);
    await peer.context().setOffline(true);
    await peer.getByText(/Disconnected/).waitFor();
    assert.equal(await peer.locator('#proof').textContent(),'');
    await peer.context().setOffline(false);
    await peer.locator('summary').waitFor();
    peer.once('dialog',d=>d.accept());
    await peer.getByText(/Endorse diff/).click();
    await peer.getByText(/Diff endorsed/).waitFor();
    await panel.getByText(/Endorsed a verified/).waitFor();
    await peer.locator('#message').fill('Please verify duplicate acknowledgements when reconnecting.');
    await peer.getByText('Send note').click();
    await panel.getByText(/Please verify/).waitFor();
    await panel.getByText('Close',{exact:true}).click();
    await host.getByText('Review · 1 connected').click();
    await panel.getByText('Revoke').click();
    await peer.getByText(/changed or revoked/).waitFor();
    assert.equal(await peer.locator('#proof').textContent(),'');
    await panel.getByLabel('Connection').selectOption('relay');
    await panel.getByText('Create invitation').click();
    await panel.getByText(/Local mobile test · port/).waitFor();
    const encrypted = await panel.locator('input[readonly]').inputValue();
    assert.ok(/^k4(\.[A-Za-z0-9_-]{43}){3}$/.test(encrypted), 'expected mobile relay invitation');
    assert.equal(await panel.locator('code').count(),0);
    await panel.getByText('End review').click();
    await panel.waitFor({state:'detached'});
    console.log('Encrypted relay invitation verified.');
    console.log('Pairing, confirmation, reconnect, discussion and revocation passed on loopback.');
  } finally {
    await browser.close();
  }
}
run(process.argv[2]).catch(e=>{console.error(e);process.exitCode=1;});
