import { chromium } from "@playwright/test";
const API="http://127.0.0.1:8000";
const b = await chromium.launch(); const c = await b.newContext({viewport:{width:1440,height:900}});
await c.route(`${API}/**`, async r => { if(r.request().method()==="OPTIONS") return r.fulfill({status:204,headers:{"access-control-allow-origin":"*","access-control-allow-headers":"*","access-control-allow-methods":"*"}}); try { const res=await r.fetch(); await r.fulfill({response:res,headers:{...res.headers(),"access-control-allow-origin":"*"}}); } catch { await r.abort(); } });
for (const [path,slug,role] of [["/setup","setup","anon"],["/share/reviewshare01","share","anon"]]) {
  const p = await c.newPage();
  if(role) await p.addInitScript(()=>localStorage.setItem("ai-workbench-session",JSON.stringify({userId:"student-002",organizationId:"org-001",role:"student",accessToken:"review-student-token-0001",expiresAt:"2099-01-01T00:00:00.000Z"})));
  for (const vp of [{width:1440,height:900,tag:"desk"},{width:390,height:844,tag:"mob"}]) {
    await p.setViewportSize({width:vp.width,height:vp.height});
    await p.goto("http://127.0.0.1:3000"+path,{waitUntil:"networkidle",timeout:40000}).catch(()=>{});
    await p.waitForTimeout(700);
    await p.screenshot({path:`/tmp/ui-review/${slug}-${vp.tag}.png`,fullPage:true});
  }
  await p.close();
}
await b.close(); console.log("ok");
