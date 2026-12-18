const { test, afterEach } = require('node:test');
const assert = require('node:assert/strict');
const nodemailer = require('nodemailer');
const contact = require('../api/contact.js');
const original = process.env.KAOS_SMTP_PASSWORD;
afterEach(() => {
  if (original === undefined) delete process.env.KAOS_SMTP_PASSWORD;
  else process.env.KAOS_SMTP_PASSWORD = original;
});
const address = 'support@kaosharness.com';
const body = {topic:'support',email:'person+bug@example.org',message:'My app stopped.\nCan you help?'};
let client = 0;
async function request(data = body, headers = {}, method = 'POST') {
  const req = {method, body:data, headers:{origin:'https://www.kaosharness.com',
    'x-vercel-forwarded-for':String(++client), 'content-type':'application/json',...headers}};
  const res = {
    headers:{}, setHeader(k,v){this.headers[k]=v;},
    status(code){this.code=code;return this;}, json(data){this.data=data;}
  };
  await contact(req, res);
  assert.equal(res.headers['Cache-Control'],'no-store');
  assert.deepEqual(res.data,{ok:res.code===200});
  return res.code;
}
function transport(t, sendMail) {
  process.env.KAOS_SMTP_PASSWORD = 'mock';
  return t.mock.method(nodemailer,'createTransport', options=>{
    assert.equal(options.auth.user,'website@kaosharness.com');
    assert.equal(options.secure,true);
    return {sendMail, close(){}};
  });
}
test('only sends plain text to the fixed support inbox', async t=>{
  const smtp = transport(t, async mail=>{
    assert.equal(mail.to,address);
    assert.equal(mail.from.address,'website@kaosharness.com');
    assert.deepEqual(mail.replyTo,{address:body.email});
    assert.equal(mail.html,undefined);
    assert.ok(mail.text.endsWith(body.message));
    return {accepted:[address]};
  });
  assert.equal(await request({...body,to:'bad@example.com',bcc:'bad@example.com'}),200);
  assert.equal(smtp.mock.calls.length,1);
});
test('rejects untrusted origins, media types, header injection and malformed submissions before SMTP',async t=>{
  const smtp=transport(t,()=>{throw Error();});
  assert.equal(await request(body,{},'GET'),405);
  assert.equal(await request(body,{origin:'https://www.kaosharness.com.example.org'}),403);
  assert.equal(await request(body,{'content-type':'text/plain'}),415);
  assert.equal(await request(body,{'content-length':'40000'}),413);
  for (const item of [{email:'foo@example.org\r\nBcc: foo@example.org'},{email:'a@b,c@d.example'},
    {email:[]},{message:[]},{message:'  '},{message:'m'.repeat(4001)},{company:'spam'}]) {
    assert.equal(await request({...body,...item}),400);
  }
  assert.equal(await request('{'),400);
  assert.equal(smtp.mock.calls.length,0);
});
test('missing credentials, rejected delivery and transport errors never report success',async t=>{
  delete process.env.KAOS_SMTP_PASSWORD;
  assert.equal(await request(),503);
  let failed=false;
  transport(t,async()=>{if(failed)throw Error('private provider detail');return {accepted:[]};});
  assert.equal(await request(),502);
  failed=true;
  assert.equal(await request(),502);
});
test('limits bursts from one client',async t=>{
  const smtp=transport(t,async()=>({accepted:[address]}));
  for(const code of [200,200,200,429])assert.equal(await request(body,{'x-vercel-forwarded-for':'same'}),code);
  assert.equal(smtp.mock.calls.length,3);
});
test('general contact has a separate fixed destination and rejects unknown routes',async t=>{
  const smtp=transport(t,async mail=>{
    assert.equal(mail.to,'contact@kaosharness.com');
    assert.equal(mail.bcc,undefined);
    return {accepted:[mail.to]};
  });
  for(const topic of [undefined,{},'constructor','__proto__','other@example.org',['support']]){
    assert.equal(await request({...body,topic}),400);
  }
  assert.equal(await request({...body,topic:'contact',to:'other@example.org'}),200);
  assert.equal(smtp.mock.calls.length,1);
});
