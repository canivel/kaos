// Only the controller sees the owner's assertions. Project scripts run inside Chrome.
const {chromium} = require(process.argv[1]);
const {spec,assets,live} = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const origin = live?.origin || "https://app.test";
const types = {html:"text/html",js:"text/javascript",mjs:"text/javascript",css:"text/css",svg:"image/svg+xml"};
async function test() {
  const browser = await chromium.launch({channel:"chrome",chromiumSandbox:true,headless:true,
    args:["--disable-background-networking",live?"--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1":"--host-resolver-rules=MAP * ~NOTFOUND","--no-proxy-server"]});
  try {
    const ctx = await browser.newContext({serviceWorkers:"block", viewport:{width:960,height:600},permissions:[]});
    let requests = 0;
    const saved = new Set();
    let stored=0;
    await ctx.routeWebSocket("**/*", ws => ws.close());
    await ctx.route("**/*", async route => {
      const req = route.request(), u = new URL(req.url());
      if (u.origin !== origin || requests > 50) return route.abort();
      if(live){
        if(!['GET','POST'].includes(req.method()) || req.isNavigationRequest() && req.method()!=='GET') return route.abort();
        if(u.pathname==='/uploads' && req.method()==='POST'){
          requests++;
        }
        return route.continue({headers:{...req.headers(),'x-kaos-fixture':live.token}});
      }
      if (u.pathname === "/uploads" && req.method() === "POST") {
        const key = req.headers()["idempotency-key"];
        saved.add(key ? "key:"+key : "request:"+requests);
        if (++requests === 1 && spec.dropFirstUpload) return route.abort("failed");
        return route.fulfill({json:{saved:saved.size}});
      }
      const file = u.pathname.slice(1);
      if (!Object.hasOwn(assets,file) || req.method() !== "GET") return route.abort();
      return route.fulfill({body:assets[file], contentType:types[file.split(".").pop().toLowerCase()]+"; charset=utf-8",
        headers:{"Content-Security-Policy":"default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"}});
    });
    const page = await ctx.newPage();
    page.setDefaultTimeout(1800);
    await page.goto(origin+"/"+spec.page,{timeout:6000});
    const steps = [];
    for (const step of spec.steps) {
      const action = Object.keys(step).find(k=>["click","fill","expect","uploads"].includes(k));
      let passed = false;
      try {
        if (step.click) await page.locator(step.click).click();
        if (step.fill) await page.locator(step.fill).fill(step.value);
        if (step.expect) {
          const item = page.locator(step.expect);
          await item.waitFor({state:"visible"});
          await page.waitForFunction(({expect,text})=>document.querySelector(expect)?.innerText?.trim()===text,step);
          if (!(await item.isVisible()) || (await item.innerText()).trim() !== step.text) throw Error();
        }
        if (step.uploads) {
          await page.waitForTimeout(300);
        }
        if(live){
          const res=await ctx.request.get(origin+'/__kaos_counts',{headers:{'x-kaos-fixture':live.token,'x-kaos-controller':live.token},timeout:1500});
          const stats=await res.json();
          stored=stats.saved;
          if (step.uploads && stats.requests!==requests) throw Error();
        } else stored=saved.size;
        if(step.uploads){
          if (stored !== step.uploads || (spec.dropFirstUpload && requests < 2)) throw Error();
        }
        passed = new URL(page.url()).origin === origin;
      } catch {}
      const frame = await page.screenshot({type:"jpeg",quality:58,animations:"disabled"});
      steps.push({action,target:step[action],passed,requests,saved:stored,
        image:frame.length<=120000 ? frame.toString("base64") : null});
      if (!passed) break;
    }
    return {passed:steps.every(s=>s.passed),steps};
  } finally {await browser.close();}
}
test().then(r=>process.stdout.write(JSON.stringify(r))).catch(e=>{console.error(e);process.exitCode=1;});
