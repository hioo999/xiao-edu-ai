/**
 * 全面冒烟测试（自包含：内部起静态服务 + puppeteer 真浏览器驱动）
 *
 * 用法：
 *   NODE_PATH=<puppeteer-core 所在 node_modules> node test-smoke-full.js
 *   NODE_PATH=... node test-smoke-full.js --only=A     # 只跑某个 case（变异测试用）
 *
 * 覆盖：首页下架/保留、加载与摄像头失败语音、第一局 3-2-1 独立数字、
 *       赢/输/平局/预备/赛点/结算语音、无手势循环提醒、节奏统一（预备后无 3-2-1）、
 *       结算不秒跳、物品识别与多人打卡（上升沿防重复）、全部静态资源可访问。
 *
 * 判据纪律：全部走兜底取值函数（返哨兵值），失败只变红不崩；退出码 + 明细三查。
 */
const http = require('http');
const fs = require('fs');
const path = require('path');
const puppeteer = require('puppeteer-core');

const ROOT = __dirname;
const CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const PORT = 8200 + (process.pid % 300);
const BASE = `http://127.0.0.1:${PORT}`;
const ONLY = (process.argv.find((a) => a.startsWith('--only=')) || '').split('=')[1] || null;

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.mp3': 'audio/mpeg',
  '.wasm': 'application/wasm',
  '.task': 'application/octet-stream',
  '.tflite': 'application/octet-stream',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.svg': 'image/svg+xml',
  '.md': 'text/plain; charset=utf-8',
};

/* ---------------- 静态服务 ---------------- */
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(req.url.split('?')[0]);
  if (p === '/') p = '/index.html';
  const full = path.resolve(ROOT, '.' + p);
  if (!full.startsWith(ROOT)) { res.writeHead(403); res.end('no'); return; }
  fs.readFile(full, (err, buf) => {
    if (err) { res.writeHead(404); res.end('not found: ' + p); return; }
    res.writeHead(200, {
      'Content-Type': MIME[path.extname(full).toLowerCase()] || 'application/octet-stream',
      'Cache-Control': 'no-store',
    });
    res.end(buf);
  });
});

/* ---------------- 断言框架 ---------------- */
let PASS = 0, FAIL = 0;
const failures = [];
function ok(name, cond, detail) {
  if (cond) { PASS++; console.log('  ✓ ' + name); }
  else { FAIL++; const line = `✗ ${name}｜${detail === undefined ? '' : detail}`; failures.push(line); console.log('  ' + line); }
}
function section(t) { console.log('\n=== ' + t + ' ==='); }

// 兜底求值：任何异常都变哨兵值，不崩测试进程
async function safe(page, fn, arg, fallback) {
  try { return await page.evaluate(fn, arg); } catch (e) { return fallback; }
}
async function waitFn(page, expr, arg, timeout, label) {
  try { await page.waitForFunction(expr, { timeout, polling: 80 }, arg); return true; }
  catch (e) { ok('等待超时: ' + label, false, String(e.message || e).slice(0, 120)); return false; }
}
// 从「上一个 key 之后」依次向后找每个 key（验证某局内的语音顺序，不回头匹配到上一局）
function seqOk(log, keys) {
  let pos = -1;
  for (const k of keys) {
    const i = log.indexOf(k, pos + 1);
    if (i < 0) return false;
    pos = i;
  }
  return true;
}

/* ---------------- 浏览器 / 页面 ---------------- */
async function newPage(browser, opts) {
  opts = opts || {};
  const page = await browser.newPage();
  const errs = [];
  page.on('pageerror', (e) => errs.push('PAGEERR ' + String(e.message || e).slice(0, 200)));
  page.on('dialog', (d) => { d.dismiss().catch(() => {}); }); // 防 alert/confirm 挂起 evaluate
  await page.evaluateOnNewDocument((o) => {
    window.__RPS_TEST__ = true;
    window.__BOOTH_TEST__ = true;
    window.__PLAYER_GESTURE__ = '石头';
    window.__FORCE_RANDOM__ = null;
    const _or = Math.random;
    Math.random = function () {
      return window.__FORCE_RANDOM__ === null ? _or() : window.__FORCE_RANDOM__;
    };
    if (o.failCam) {
      try {
        Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {
          configurable: true,
          value: () => Promise.reject(new Error('模拟摄像头被拒绝')),
        });
      } catch (e) {
        try { navigator.mediaDevices.getUserMedia = () => Promise.reject(new Error('模拟摄像头被拒绝')); } catch (e2) {}
      }
    }
  }, { failCam: !!opts.failCam });
  await page.goto(BASE + '/index.html', { waitUntil: 'domcontentloaded', timeout: 30000 });
  await page.waitForFunction('window.__APP_READY===true', { timeout: 25000 });
  return { page, errs };
}

async function setPlayer(page, name) {
  await page.evaluate((n) => { window.__PLAYER_GESTURE__ = n; }, name);
}
async function setCpu(page, r) {
  // r: 0.05=石头 0.40=剪刀 0.80=布（RPS_NAMES 下标由 Math.random*3 决定）
  await page.evaluate((v) => { window.__FORCE_RANDOM__ = v; }, r);
}
async function vlog(page) { return await safe(page, () => window.__rps.voiceLog(), null, ['<SENTINEL>']); }

async function enterGesture(page, gesture) {
  await page.evaluate((g) => {
    window.__detectCalls = 0;
    window.__rps.setDetect(() => {
      window.__detectCalls++;
      return { hands: [{ name: window.__PLAYER_GESTURE__, score: 0.95, lm: null }] };
    });
    window.__PLAYER_GESTURE__ = g || '石头';
  }, gesture || '石头');
  await page.evaluate(() => document.querySelector('.mode-card[data-mode="gesture"]').click());
  // 等摄像头 + 模型加载完成、loopGesture 真正跑起来
  await waitFn(page, 'document.getElementById("screen-gesture").classList.contains("active")', null, 30000, '进入手势屏');
  await waitFn(page, 'window.__detectCalls > 3', null, 20000, '手势循环跑起来');
}

async function waitJudge(page, prev, timeout) {
  const hit = await waitFn(page, (p) => {
    try { const j = window.__rps.lastJudge(); return j && j !== p; } catch (e) { return false; }
  }, prev, timeout || 20000, '新一局判定');
  if (!hit) return '<TIMEOUT>';
  return await safe(page, () => window.__rps.lastJudge(), null, '<SENTINEL>');
}

/* ================= Case A：主流程长链 ================= */
async function caseA(browser) {
  section('Case A · 首页结构 + 第一局 3-2-1 + 赢/输/平 + 结算不秒跳');
  const { page, errs } = await newPage(browser);

  // 1) 加载与首页结构
  const boot = await safe(page, () => ({
    ready: window.__APP_READY === true,
    cards: document.querySelectorAll('.mode-card').length,
    firstMode: (document.querySelectorAll('.mode-card')[0] || {}).dataset
      ? document.querySelectorAll('.mode-card')[0].dataset.mode : '<none>',
    objSection: !!document.getElementById('screen-object'),
    faceSection: !!document.getElementById('screen-face'),
    attractActive: document.getElementById('screen-attract').classList.contains('active'),
  }), null, { ready: false, cards: -1, firstMode: '<err>', objSection: false, faceSection: false, attractActive: false });
  ok('A01 __APP_READY 已置位', boot.ready === true, JSON.stringify(boot));
  ok('A02 首页只剩 1 个可点击 mode-card（下架生效）', boot.cards === 1, 'cards=' + boot.cards);
  ok('A03 唯一卡片是手势模式', boot.firstMode === 'gesture', boot.firstMode);
  ok('A04 物品/人脸 section 仍在（功能保留）', boot.objSection && boot.faceSection, JSON.stringify(boot));
  ok('A05 启动落在吸引屏', boot.attractActive === true, boot.attractActive);

  // 2) 点开始体验 → 菜单
  await page.evaluate(() => document.getElementById('btn-start').click());
  const menuActive = await safe(page, () => document.getElementById('screen-menu').classList.contains('active'), null, false);
  ok('A06 点开始体验进入菜单屏', menuActive === true, menuActive);

  // 3) 进手势模式（加载语音 + 开始按钮可见）
  await enterGesture(page, '石头');
  const lg = await vlog(page);
  ok('A07 加载中语音 loading 已播', lg.indexOf('loading') >= 0, lg.join(','));
  const btn = await safe(page, () => {
    const b = document.getElementById('rps-start');
    const r = b.getBoundingClientRect();
    return { hidden: b.classList.contains('hidden'), w: Math.round(r.width), h: Math.round(r.height),
             inView: r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight,
             phase: window.__rps.phase(), detectCalls: window.__detectCalls };
  }, null, { hidden: true, w: 0, h: 0, inView: false, phase: '<err>', detectCalls: 0 });
  ok('A08 开始按钮未隐藏', btn.hidden === false, JSON.stringify(btn));
  ok('A09 开始按钮有实际尺寸（未被 CSS 挤没）', btn.w > 40 && btn.h > 30, JSON.stringify(btn));
  ok('A10 开始按钮在视口内可见（不被遮挡）', btn.inView === true, JSON.stringify(btn));
  ok('A11 初始相位 idle', btn.phase === 'idle', btn.phase);
  ok('A12 手势循环确实在跑（detectCalls>3）', btn.detectCalls > 3, btn.detectCalls);

  // 4) 第一局：玩家石头 / 电脑剪刀 → 赢
  await setCpu(page, 0.40);
  await page.evaluate(() => window.__rps.clickStart());
  const counted = await waitFn(page, (p) => {
    try { return window.__rps.phase() === 'count'; } catch (e) { return false; }
  }, null, 6000, '第一局进入倒计时');
  ok('A13 点开始 → 进入 count 相位', counted, '');
  await waitFn(page, 'window.__countLog && window.__countLog.length >= 3', null, 12000, '三声数字播完');
  const j1 = await waitJudge(page, '', 20000);
  const cnt1 = await safe(page, () => window.__countLog || [], null, []);
  const vl1 = await vlog(page);
  ok('A14 第一局三声独立数字 = [3,2,1]', JSON.stringify(cnt1.slice(0, 3)) === '[3,2,1]', JSON.stringify(cnt1));
  ok('A15 第一局语音顺序 first→win', seqOk(vl1, ['first', 'win']), vl1.join(','));
  ok('A16 第一局判玩家赢', String(j1).indexOf('你赢了') >= 0, j1);
  const round1 = await safe(page, () => window.__rps.round(), null, -1);
  ok('A17 赢一局后 round=1', round1 === 1, round1);

  // 5) 第二局：预备（无 3-2-1）/ 玩家石头 / 电脑布 → 输
  await setCpu(page, 0.80);
  const j2 = await waitJudge(page, j1, 22000);
  const cnt2 = await safe(page, () => window.__countLog || [], null, []);
  const vl2 = await vlog(page);
  ok('A18 第二局走预备 next 语音', vl2.indexOf('next') >= 0, vl2.join(','));
  ok('A19 预备后不再 3-2-1（countLog 未增长）', cnt2.length === cnt1.length, `before=${cnt1.length} after=${cnt2.length}`);
  ok('A20 第二局语音顺序 next→lose', seqOk(vl2, ['next', 'lose']), vl2.join(','));
  ok('A21 第二局判电脑赢', String(j2).indexOf('电脑赢了') >= 0, j2);
  const round2 = await safe(page, () => window.__rps.round(), null, -1);
  ok('A22 输一局后 round=2', round2 === 2, round2);

  // 6) 第三局：平局（不计局数），并让本轮结束（setBest(1) 使下一判定 matchOver）
  await setCpu(page, 0.05);
  await page.evaluate(() => window.__rps.setBest(1)); // 1 局 1 胜制 → 本局判定后结算
  const j3 = await waitJudge(page, j2, 24000);
  const vl3 = await vlog(page);
  ok('A23 第三局判平局', String(j3).indexOf('平局') >= 0, j3);
  ok('A24 平局有 tie 语音', vl3.indexOf('tie') >= 0, vl3.join(','));
  const round3 = await safe(page, () => window.__rps.round(), null, -1);
  ok('A25 平局不计局数（round 仍为 2）', round3 === 2, round3);

  // 7) 结算：分胜负语音 + 不秒跳 + 结束后回开始按钮
  const fin = await waitFn(page, 'window.__rps.finalHidden() === false', null, 8000, '结算横幅出现');
  ok('A26 一轮结束弹出结算横幅', fin, '');
  const vl4 = await vlog(page);
  ok('A27 结算播分胜负语音（endwin/endlose）', vl4.indexOf('endwin') >= 0 || vl4.indexOf('endlose') >= 0, vl4.join(','));
  const finalText = await safe(page, () => window.__rps.finalText(), null, '<err>');
  ok('A28 结算文案含比分', /\d+\s*:\s*\d+/.test(String(finalText)), finalText);
  await new Promise((r) => setTimeout(r, 6000)); // 等 6 秒，验证不会秒跳首页
  const still = await safe(page, () => ({
    finalHidden: window.__rps.finalHidden(),
    attract: document.getElementById('screen-attract').classList.contains('active'),
  }), null, { finalHidden: true, attract: true });
  ok('A29 结算后 6 秒仍停留结算（不秒跳首页）', still.finalHidden === false && still.attract === false, JSON.stringify(still));
  await page.evaluate(() => document.getElementById('btn-rf-end').click());
  const after = await safe(page, () => ({
    finalHidden: window.__rps.finalHidden(),
    startHidden: window.__rps.startBtnHidden(),
    phase: window.__rps.phase(),
  }), null, { finalHidden: true, startHidden: true, phase: '<err>' });
  ok('A30 点结束对战 → 结算收起、开始按钮回归', after.finalHidden === true && after.startHidden === false, JSON.stringify(after));

  ok('A31 全程无 pageerror', errs.length === 0, errs.slice(0, 3).join(' | '));
  await page.close();
}

/* ================= Case B：无手势循环提醒 ================= */
async function caseB(browser) {
  section('Case B · 没识别到手势 → 持续语音提醒（含加载期误点不卡死）');
  const { page, errs } = await newPage(browser);
  await page.evaluate(() => {
    window.__detectCalls = 0;
    window.__rps.setDetect(() => { window.__detectCalls++; return { hands: [] }; }); // 永远看不到手
  });
  await page.evaluate(() => document.querySelector('.mode-card[data-mode="gesture"]').click());
  await waitFn(page, 'document.getElementById("screen-gesture").classList.contains("active")', null, 30000, '进入手势屏');
  // 模型加载期间误点「开始」：若无 isLoading 守卫，随后 enterGesture→closeRPS 会清掉倒计时，
  // 造成「播了 first 但 3-2-1 永不结束」的卡死。等 5 秒验证不留半截倒计时。
  await page.evaluate(() => window.__rps.clickStart());
  await waitFn(page, 'window.__detectCalls > 3', null, 20000, '模型加载完成/手势循环跑起来');
  await new Promise((r) => setTimeout(r, 5000));
  const g = await safe(page, () => ({ vl: window.__rps.voiceLog(), phase: window.__rps.phase() }),
    null, { vl: ['<SENTINEL>'], phase: '<err>' });
  const firstI = g.vl.indexOf('first');
  const finished = ['win', 'lose', 'tie', 'nogesture'].some((k) => g.vl.indexOf(k) >= 0);
  ok('B00 加载期误点不留半截倒计时（first 若播则必须走完到出拳/提醒）',
    firstI < 0 || finished, g.vl.join(',') + ' phase=' + g.phase);

  // 正常点开始（真正进入无手势循环）
  await page.evaluate(() => window.__rps.clickStart());
  await new Promise((r) => setTimeout(r, 13000));
  const st = await safe(page, () => ({
    vl: window.__rps.voiceLog(), judge: window.__rps.lastJudge(),
  }), null, { vl: ['<SENTINEL>'], judge: '<err>' });
  const ng = st.vl.filter((x) => x === 'nogesture').length;
  ok('B01 没手势时播 nogesture 语音', ng >= 1, st.vl.join(','));
  ok('B02 一直不比会重复提醒（nogesture ≥ 2）', ng >= 2, 'nogesture=' + ng);
  ok('B03 没手势不会误判胜负', st.vl.filter((x) => ['win', 'lose', 'tie'].includes(x)).length === 0, st.vl.join(','));
  ok('B04 没有产生任何判定', String(st.judge) === '' || String(st.judge) === '<err>', st.judge);
  ok('B05 无 pageerror', errs.length === 0, errs.slice(0, 3).join(' | '));
  await page.close();
}

/* ================= Case C：赛点 + 你赢结算 ================= */
async function caseC(browser) {
  section('Case C · 赛点语音 + 玩家赢下整轮（endwin）');
  const { page, errs } = await newPage(browser);
  await enterGesture(page, '石头');
  await page.evaluate(() => window.__rps.setBest(3)); // 3 局 2 胜制，先赢 1 局即触发赛点
  await setCpu(page, 0.40); // 电脑剪刀 → 玩家赢
  await page.evaluate(() => window.__rps.clickStart());
  const j1 = await waitJudge(page, '', 22000);
  ok('C01 先赢一局', String(j1).indexOf('你赢了') >= 0, j1);
  // 赛点局：预备应播 matchpoint 而不是 next
  await waitFn(page, 'window.__rps.voiceLog().indexOf("matchpoint") >= 0', null, 12000, '赛点语音出现');
  const vlA = await vlog(page);
  ok('C02 赛点局播 matchpoint 语音', vlA.indexOf('matchpoint') >= 0, vlA.join(','));
  ok('C03 赛点局不重复播 next（matchpoint 替代预备）', vlA.filter((x) => x === 'next').length === 0, vlA.join(','));
  const j2 = await waitJudge(page, j1, 26000);
  ok('C04 再赢一局拿下整轮', String(j2).indexOf('你赢了') >= 0, j2);
  const fin = await waitFn(page, 'window.__rps.finalHidden() === false', null, 8000, '结算出现');
  ok('C05 结算横幅出现', fin, '');
  const vlB = await vlog(page);
  ok('C06 结算播 endwin（你赢专属）', vlB.indexOf('endwin') >= 0, vlB.join(','));
  const ft = await safe(page, () => window.__rps.finalText(), null, '<err>');
  ok('C07 结算标题是玩家赢', String(ft).indexOf('赢') >= 0, ft);
  ok('C08 无 pageerror', errs.length === 0, errs.slice(0, 3).join(' | '));
  await page.close();
}

/* ================= Case D：摄像头失败语音 ================= */
async function caseD(browser) {
  section('Case D · 摄像头启动失败 → camfail 语音 + 可见报错');
  const { page, errs } = await newPage(browser, { failCam: true });
  await page.evaluate(() => document.getElementById('btn-start').click());
  await page.evaluate(() => document.querySelector('.mode-card[data-mode="gesture"]').click());
  const hit = await waitFn(page, 'window.__voiceLog && window.__voiceLog.indexOf("camfail") >= 0', null, 12000, 'camfail 语音');
  ok('D01 摄像头失败播 camfail 语音', hit, '');
  const badge = await safe(page, () => {
    const b = document.getElementById('badge');
    const t = document.getElementById('badge-text');
    return { hidden: b.classList.contains('hidden'), text: t ? t.textContent : '' };
  }, null, { hidden: true, text: '<err>' });
  ok('D02 页面内可见报错横幅', badge.hidden === false, JSON.stringify(badge));
  ok('D03 报错文案含「摄像头启动失败」', String(badge.text).indexOf('摄像头启动失败') >= 0, badge.text);
  ok('D04 无 pageerror（失败被正常兜住）', errs.length === 0, errs.slice(0, 3).join(' | '));
  await page.close();
}

/* ================= Case E：物品 / 人脸功能保留 ================= */
async function caseE(browser) {
  section('Case E · 物品识别 + 多人打卡（下架但功能保留）');
  const { page, errs } = await newPage(browser);

  // 物品：注入高置信度 → 4 帧稳定后出结果
  await page.evaluate(() => {
    window.__booth.setObjClassify(() => [{ name: '苹果', score: 0.92 }]);
    window.__booth.enterObject();
  });
  const objHit = await waitFn(page, 'window.__booth.objBest() !== null', null, 8000, '物品稳定结论');
  ok('E01 物品识别能出稳定结论', objHit, '');
  const obj = await safe(page, () => ({
    best: window.__booth.objBest(),
    resultHidden: window.__booth.objResultHidden(),
  }), null, { best: null, resultHidden: true });
  ok('E02 结论名称正确（苹果）', obj.best && obj.best.name === '苹果', JSON.stringify(obj));
  ok('E03 物品结果区显示', obj.resultHidden === false, JSON.stringify(obj));

  // 低置信度 → 应提示「靠近一点」
  await page.evaluate(() => window.__booth.setObjClassify(() => [{ name: '未知', score: 0.10 }]));
  const hintHit = await waitFn(page, 'window.__booth.objHintHidden() === false', null, 6000, '低置信度提示');
  ok('E04 低置信度给出「靠近一点」引导', hintHit, '');
  const hint = await safe(page, () => window.__booth.objHintText(), null, '<err>');
  ok('E05 引导文案含靠近提示', String(hint).indexOf('靠近') >= 0, hint);

  // 人脸：同时 2 张合格脸 → 一次入场 +2
  await page.evaluate(() => {
    window.__booth.setFaceDetect(() => [
      { box: { originX: 0.30, originY: 0.30, width: 0.18, height: 0.18 }, quality: { ok: true, guide: '' } },
      { box: { originX: 0.60, originY: 0.30, width: 0.18, height: 0.18 }, quality: { ok: true, guide: '' } },
    ]);
    window.__booth.enterFace();
  });
  await waitFn(page, 'window.__booth.faceCount() >= 2', null, 8000, '多人打卡计数');
  const fc1 = await safe(page, () => ({
    count: window.__booth.faceCount(),
    cardHidden: window.__booth.faceCardHidden(),
  }), null, { count: -1, cardHidden: true });
  ok('E06 多人一次入场按人数 +2', fc1.count === 2, JSON.stringify(fc1));
  ok('E07 打卡弹出纪念卡', fc1.cardHidden === false, JSON.stringify(fc1));
  await new Promise((r) => setTimeout(r, 2500)); // 停留 2.5 秒，验证上升沿不重复计数
  const fc2 = await safe(page, () => window.__booth.faceCount(), null, -1);
  ok('E08 停留不重复计数（仍是 2）', fc2 === 2, 'count=' + fc2);

  // 离场再入场 → 再 +2（防抖 1.5s 后）
  await page.evaluate(() => window.__booth.setFaceDetect(() => []));
  await new Promise((r) => setTimeout(r, 400));
  await page.evaluate(() => window.__booth.setFaceDetect(() => [
    { box: { originX: 0.32, originY: 0.32, width: 0.18, height: 0.18 }, quality: { ok: true, guide: '' } },
    { box: { originX: 0.62, originY: 0.32, width: 0.18, height: 0.18 }, quality: { ok: true, guide: '' } },
  ]));
  await waitFn(page, 'window.__booth.faceCount() >= 4', null, 8000, '二次入场计数');
  const fc3 = await safe(page, () => window.__booth.faceCount(), null, -1);
  ok('E09 离场再入场再 +2（共 4）', fc3 === 4, 'count=' + fc3);
  ok('E10 无 pageerror', errs.length === 0, errs.slice(0, 3).join(' | '));
  await page.close();
}

/* ================= Case F：静态资源可访问 ================= */
function fetchStatus(p) {
  return new Promise((resolve) => {
    http.get({ host: '127.0.0.1', port: PORT, path: p }, (res) => {
      let size = 0;
      res.on('data', (d) => { size += d.length; });
      res.on('end', () => resolve({ code: res.statusCode, ct: res.headers['content-type'] || '', size }));
    }).on('error', (e) => resolve({ code: 0, ct: '', size: 0, err: e.message }));
  });
}
async function caseF() {
  section('Case F · 全部静态资源可访问（含 17 段语音与模型文件）');
  const voices = ['first', 'next', 'win', 'lose', 'tie', 'nogesture', 'again', 'matchpoint',
    'camfail', 'loading', 'endwin', 'endlose', 'count3', 'count2', 'count1'];
  let bad = [];
  for (const v of voices) {
    const r = await fetchStatus('/audio/' + v + '.mp3');
    if (r.code !== 200 || r.size < 1000 || r.ct.indexOf('audio') < 0) bad.push(v + ':' + JSON.stringify(r));
  }
  ok('F01 17 段语音全部 200 / audio / 非空', bad.length === 0, bad.join(' | '));

  const core = ['/index.html', '/js/app.js', '/js/ui.js', '/js/camera.js', '/js/gesture.js',
    '/js/object.js', '/js/face.js', '/js/mediapipe.js', '/css/style.css',
    '/vendor/mediapipe/vision_bundle.js', '/vendor/mediapipe/wasm/vision_wasm_internal.wasm',
    '/vendor/mediapipe/wasm/vision_wasm_internal.js', '/vendor/mediapipe/hand_landmarker.task',
    '/vendor/mediapipe/face_landmarker.task', '/vendor/mediapipe/efficientnet_lite0.tflite'];
  let bad2 = [];
  for (const p of core) {
    const r = await fetchStatus(p);
    if (r.code !== 200 || r.size === 0) bad2.push(p + ':' + JSON.stringify(r));
  }
  ok('F02 核心脚本/样式/模型文件全部 200 非空', bad2.length === 0, bad2.join(' | '));
  const wasm = await fetchStatus('/vendor/mediapipe/wasm/vision_wasm_internal.wasm');
  ok('F03 wasm 返回 application/wasm（可被流式编译）', wasm.ct.indexOf('wasm') >= 0, wasm.ct);
}

/* ================= 主流程 ================= */
(async () => {
  process.on('unhandledRejection', (e) => {
    console.log('✗ FATAL unhandledRejection: ' + String((e && e.message) || e).slice(0, 200));
    try { server.close(); } catch (x) {}
    process.exit(2);
  });

  await new Promise((r) => server.listen(PORT, '127.0.0.1', r));
  console.log('静态服务已启动: ' + BASE);

  // 每个 case 用独立 browser 实例：假摄像头设备是 per-browser 的，
  // 复用同一 browser 时上一个 case 未 stopCamera 的 stream 会占用设备，导致后续 case getUserMedia 失败（flaky）。
  let seq = 0;
  const launch = () => puppeteer.launch({
    executablePath: CHROME, headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage',
      '--user-data-dir=/tmp/smokefull-' + process.pid + '-' + (++seq),
      '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
      '--autoplay-policy=no-user-gesture-required'],
  });

  const cases = { A: caseA, B: caseB, C: caseC, D: caseD, E: caseE };
  try {
    for (const k of Object.keys(cases)) {
      if (ONLY && ONLY !== k) continue;
      let br = null;
      try {
        br = await launch();
        await cases[k](br);
      } catch (e) {
        ok('Case ' + k + ' 未捕获异常', false, String((e && e.stack) || e).slice(0, 300));
      } finally {
        if (br) { try { await br.close(); } catch (e) {} }
      }
    }
    if (!ONLY || ONLY === 'F') {
      try { await caseF(); }
      catch (e) { ok('Case F 未捕获异常', false, String((e && e.stack) || e).slice(0, 300)); }
    }
  } finally {
    server.close();
  }

  console.log('\n================ 汇总 ================');
  console.log(`通过 ${PASS}｜失败 ${FAIL}`);
  if (failures.length) { console.log('--- 失败明细 ---'); failures.forEach((f) => console.log(f)); }
  process.exit(FAIL > 0 ? 1 : 0);
})();
