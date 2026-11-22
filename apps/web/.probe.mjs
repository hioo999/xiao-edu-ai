import { chromium } from "@playwright/test";
const b = await chromium.launch(); const c = await b.newContext({viewport:{width:1440,height:900}});
await c.route("http://127.0.0.1:8000/**", async r => { try { const res = await r.fetch(); await r.fulfill({response:res, headers:{...res.headers(),"access-control-allow-origin":"*"}}); } catch { await r.abort(); } });
const p = await c.newPage();
await p.addInitScript(()=>localStorage.setItem("ai-workbench-session",JSON.stringify({userId:"student-002",organizationId:"org-001",role:"student",accessToken:"review-student-token-0001",expiresAt:"2099-01-01T00:00:00.000Z"})));
p.on("response", r => { if (r.status()>=400) console.log(r.status(), r.url().slice(0,140)); });
await p.goto("http://127.0.0.1:3000/", {waitUntil:"networkidle"});
await p.waitForTimeout(800);
await b.close();
