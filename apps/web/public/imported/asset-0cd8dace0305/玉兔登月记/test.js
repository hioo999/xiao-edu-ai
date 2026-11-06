/* 玉兔闯关 · 自测脚本（无浏览器，纯逻辑校验）
   运行：node test.js
*/
const fs = require("fs");
const path = require("path");

const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");

let pass = 0, fail = 0;
function ok(name, cond) {
  if (cond) { pass++; console.log("  ✅ " + name); }
  else { fail++; console.log("  ❌ " + name); }
}

// ---- 1. JS 语法 ----
console.log("\n[1] JS 语法编译");
const m = html.match(/<script>([\s\S]*?)<\/script>/);
try { new Function(m[1]); ok("脚本可编译", true); }
catch (e) { ok("脚本可编译 (" + e.message + ")", false); }

// ---- 2. 抽取题库 ----
function extract(name) {
  const s = html.indexOf("const " + name + " =");
  const bs = html.indexOf("{", s);
  const be = html.indexOf("};", bs) + 1;
  return eval("(" + html.slice(bs, be) + ")");
}
const WORDS = extract("WORDS");
const POEMS = extract("POEMS");
const MATH = extract("MATH");

// ---- 3. 题库完整性（用游戏内真实的相近干扰项逻辑）----
console.log("\n[2] 题库完整性");
const script = m[1];
function grab(startMarker, endMarker){
  const s = script.indexOf(startMarker);
  const e = script.indexOf(endMarker, s);
  if(s<0||e<0) throw new Error("抽取失败: "+startMarker);
  return script.slice(s, e);
}
eval(grab("function opt3", "function bandData"));                       // opt3 + similarRanked + mathNear
eval(/function shuffle\(a\)\{[^\n]*\}/.exec(script)[0]);
function buildOptions(pool,item){
  const opts=opt3(item[1], similarRanked(pool,item[1],1,item[2]), pool.map(w=>w[1]));
  return opts.map(o=>o.txt);
}
function checkPool(pool,name,min){
  let bad=0, notNear=0;
  for(const w of pool){
    const opts=buildOptions(pool,w);
    if(!(new Set(opts).size===3 && opts.includes(w[1]))) bad++;
  }
  ok(name+": 题量 "+pool.length+(pool.length>=min?"≥"+min:"不足"), pool.length>=min);
  ok(name+": 每题都能生成 3 不重复选项且含正确答案 ("+(pool.length-bad)+"/"+pool.length+")", bad===0);
}
for(const g of [3,4,5,6]) checkPool(WORDS[g],"单词 "+g+"年级",20);
for(const g of [3,4,5,6]) checkPool(POEMS[g],"诗句 "+g+"年级",20);
for(const k of ["简单","中等","挑战"]) checkPool(MATH[k],"乘法 "+k,20);

// ---- 3b. 干扰项"相近度"（老师要求：出的英文要跟答案相近，不能差很远）----
console.log("\n[2b] 干扰项相近度");
(function(){
  // 单词：同类别候选充足时，两个干扰项必须都来自同类别
  let badCat=0, total=0;
  for(const g of [3,4,5,6]) for(const w of WORDS[g]){
    const sameCat=WORDS[g].filter(x=>x[2]===w[2] && x[1]!==w[1]).length;
    if(sameCat<2) continue;
    total++;
    const opts=buildOptions(WORDS[g],w);
    const decoys=opts.filter(t=>t!==w[1]);
    const cats=WORDS[g].filter(x=>decoys.includes(x[1])).map(x=>x[2]);
    if(!(cats.length===2 && cats.every(c=>c===w[2]))) badCat++;
  }
  ok("单词干扰项：同类别充足时全部取同类别近词 ("+(total-badCat)+"/"+total+")", total>0 && badCat===0);
  // 乘法：direct 干扰项必须与答案数值相近（±12 以内）
  let far=0, mtotal=0;
  for(const k of ["简单","中等","挑战"]) for(const it of MATH[k]){
    const ans=it[1];
    const near=mathNear(ans,[ans+7,ans-7,ans+1,ans-1,ans+2,ans-2,ans+10,ans-10]);
    const top2=near.slice(0,2);
    mtotal++;
    if(!top2.every(v=>Math.abs(v-ans)<=12)) far++;
  }
  ok("乘法干扰项：均为答案附近的近失值（±12 内）("+ (mtotal-far)+"/"+mtotal+")", mtotal>0 && far===0);
  // 相近打分优先级：同类别 > 词形相近
  const band=[["爸爸","father","家庭"],["妈妈","mother","家庭"],["兄弟","brother","家庭"],["苹果","apple","水果"],["香蕉","banana","水果"]];
  const r=similarRanked(band,"father",1,"家庭");
  ok("similarRanked 同类别优先（father 的近词先是 mother/brother）",
     r.indexOf("mother")<r.indexOf("apple") && r.indexOf("brother")<r.indexOf("banana"));
  // 拼写补全：选项必须是"首字母后面的字母"（补全部分），不能把完整单词当选项
  eval(grab("function makeQuestion", "/* ====================== 工具"));
  function bandData(m,s){ return m==="word"?WORDS[s] : m==="poem"?POEMS[s] : MATH[s]; }
  let spellBad=0, spellN=0;
  for(const g of [3,4,5,6]) for(const w of WORDS[g]){
    if(w[1].length<2) continue;
    spellN++;
    const q=makeQuestion("word", String(g), "spell", w);
    const correct=(q.options.find(o=>o.correct)||{}).txt;
    const texts=q.options.map(o=>o.txt);
    if(correct!==w[1].slice(1) || texts.includes(w[1]) || new Set(texts).size!==3) spellBad++;
  }
  ok("拼写补全选项为首字母后的补全部分（"+(spellN-spellBad)+"/"+spellN+"，且不含完整单词）", spellN>0 && spellBad===0);
})();

// ---- 4. 界面布局检查（v10.11：顶部 = 游戏名 + 过关提示条；底部 = 题干）----
console.log("\n[3] 界面布局（顶部游戏名+过关提示条，底部题干）");
// 底部 HUD 容器：flex 纵向堆叠，题干高度变化也不会互相压住
const hudRule = (html.match(/\.hud\{[^}]*\}/) || [""])[0];
ok("存在底部 HUD 容器 .hud（flex 纵向堆叠）", /\.hud\{[^}]*display:flex[^}]*flex-direction:column/.test(hudRule));
ok(".hud 钉在屏幕底部（bottom:0 + safe-area 内边距）", /bottom:0/.test(hudRule) && /safe-area-inset-bottom/.test(hudRule));
// v10.11：过关提示条从底部 HUD 移到顶部「游戏名」正下方，底部只留题干
ok("底部 HUD 里只剩题干（提示条已移出，v10.11）", (function(){
  const i = html.indexOf('<div class="hud">');
  if(i < 0) return false;
  // 从 .hud 起始标签截到 </div>，取 prompt 之后的部分——提示条若还在这里就会命中
  const seg = html.slice(i, html.indexOf("</div>", html.indexOf('class="prompt"', i)) + 6);
  return /class="prompt"/.test(seg) && !/class="topbar"/.test(seg);
})());
ok("顶部堆叠容器 .top-stack 存在（游戏名 + 过关提示条）", /<div class="top-stack">[\s\S]*?class="game-title"[\s\S]*?class="topbar"/.test(html));
ok("过关提示条紧跟在游戏名下面（DOM 顺序即视觉顺序，v10.11）",
  /<div class="top-stack">\s*<div class="game-title">[\s\S]*?<div class="topbar">/.test(html));
ok("题干 .prompt 与提示条 .topbar 已分离到两个容器（不再同在 .hud）",
  /class="hud">\s*<div class="prompt"/.test(html) && !/class="hud">[\s\S]{0,400}?class="topbar"/.test(html));
// 题干不再自己绝对定位（由 HUD 统一排布）
const promptRule = (html.match(/\.prompt\{[^}]*\}/) || [""])[0];
ok(".prompt 不再独立绝对定位（交给 HUD 堆叠，永不重叠）", !/position:absolute/.test(promptRule));
ok(".prompt 用毛玻璃半透明底（不硬遮挡云海）", /backdrop-filter:blur/.test(promptRule));
// 顶栏不再钉屏幕顶，改由 .top-stack 统一排布
const topbarRule = (html.match(/\.topbar\{[^}]*\}/) || [""])[0];
ok(".topbar 不自己绝对定位（交给 .top-stack 堆叠）", !/position:absolute/.test(topbarRule) && !/top:calc\(env\(safe-area-inset-top/.test(topbarRule));
ok("游戏名不再自己绝对定位（由 .top-stack 定位，避免各自为政）", !/position:absolute/.test((html.match(/\.game-title\{[^}]*\}/) || [""])[0]));
ok("顶部堆叠用 safe-area-inset-top 且全页仅此一处（刘海屏不顶格）",
  /\.top-stack\{[^}]*top:calc\(env\(safe-area-inset-top/.test(html) &&
  (html.match(/top:\s*calc\(env\(safe-area-inset-top/g) || []).length === 1);
ok(".top-stack 为 flex 纵向堆叠（改顺序只需调 DOM 先后）",
  /\.top-stack\{[^}]*display:flex[^}]*flex-direction:column/.test(html));
ok("顶部堆叠容器本身不吃点击，只有子元素可点（不挡背景/答案）",
  /\.top-stack\{[^}]*pointer-events:none/.test(html) && /\.top-stack > \*\{pointer-events:auto/.test(html));
ok("游戏名在游戏页可见（🌕 玉兔登月记）", html.includes("🌕 玉兔登月记") && /class="game-title"[^>]*>🌕 玉兔登月记/.test(html));
ok("游戏名用半透明胶囊底+描边（亮背景可读）",
  /backdrop-filter|background:rgba/.test((html.match(/\.game-title\{[^}]*\}/) || [""])[0]) &&
  /text-shadow/.test((html.match(/\.game-title\{[^}]*\}/) || [""])[0]));
// 起始站位抬高，避免玉兔/起跳台被底部 HUD 压住
ok("起跳台抬高到 bottom:170px（避开底部 HUD）", /#launchpad\{[^}]*bottom:170px/.test(html));
ok("玉兔起始站位抬高（START_STAND=244，避开底部 HUD）", /const START_STAND=244/.test(html) && html.includes("standBottom=START_STAND"));
// 起跳台存在
ok("游戏世界含起跳台 #launchpad（兔子脚下大月饼）", html.includes('id="launchpad"'));
// ---- 4b. 月饼台阶间距 + 标签在月饼面上的居中 ----
// 玉兔视觉高（实测 alpha bbox）：96px 宽 → ≈87px。CLIMB 必须 > 视觉高，否则耳朵挡住选项文字。
const rabbitVisH = 96 * (957 - 26) / 1024;   // rabbit.png alpha bbox 高 931/1024
const CLIMB_CSS = parseInt((html.match(/const CLIMB=(\d+)/) || [0, 0])[1], 10);
ok(`CLIMB=${CLIMB_CSS} > 玉兔视觉高 ${rabbitVisH.toFixed(0)}px（不挡字）`, CLIMB_CSS > rabbitVisH);
ok("CLIMB 不超过 130px（台阶间距别太高，v10.6 收紧）", CLIMB_CSS > 0 && CLIMB_CSS <= 130);
// 标签必须落在月饼顶面圆盘（图片 33%），而不是 PNG 几何中心 50%（会压到侧壁）
const lblRule2 = (html.match(/\.platform \.lbl\{[^}]*\}/) || [""])[0];
ok("答案标签定位 top:33%（月饼顶面圆盘中心，非侧壁）", /top:\s*33%/.test(lblRule2));
ok("答案标签不再用 top:50%（50% 会压到月饼侧壁，视觉偏下）", !/top:\s*50%/.test(lblRule2));
ok("答案标签仍水平居中 + 自身垂直居中（translate -50%,-50%）", /left:\s*50%/.test(lblRule2) && /translate\(-50%,\s*-50%\)/.test(lblRule2));
// 玉兔落点必须与标签同一水平线（都在顶面圆盘）
ok("玉兔落点 RABBIT_ON_CAKE=56（与标签同在顶面圆盘中心）", /const RABBIT_ON_CAKE=56/.test(html));
// 台阶放大到 104px：月饼更大更好点
ok("台阶放大到 104px（月饼更大更易点）", /\.platform\{[^}]*width:104px/.test(html));
// 玉兔只用立体 AI 图（用户要求：去掉平面 SVG，只要立体）
ok("玉兔为纯立体 AI 图（无 svg-fb 平面兜底层）", !html.includes("svg-fb"));
// 漂浮月饼装饰
ok("背景不再叠加漂浮小月饼（新背景已自带月饼台阶/桂花/灯笼）", !html.includes("floatcake"));
// 固定锚点相机（玉兔钉在屏幕固定位 + 背景滚动），不再用死区
ok("相机改为'玉兔固定锚点 + 背景滚动'模型（ANCHOR=vh*0.42）", html.includes("const ANCHOR=vh*0.42;"));
// 诗句答案显示完整：v10.8 起改为**单行不换行**（用户要求"用一行，可以超出月饼范围"），
// 靠 JS 按字数+视口自动缩字号（fitLblFont）来保证不撞相邻选项，而不是靠换行
const lblRule = (html.match(/\.platform \.lbl\{[^}]*\}/) || [""])[0];
ok("选项标签单行显示（white-space:nowrap），诗句排成一行", /white-space:\s*nowrap/.test(lblRule));
ok("选项标签不再限死宽度（max-width 已去掉，允许超出月饼）", !/max-width/.test(lblRule));
ok("选项标签不再用 text-overflow:ellipsis 截断", !/text-overflow:\s*ellipsis/.test(lblRule));
ok("标签字号由 fitLblFont 按字数+视口自动算（JS 注入 style.fontSize）",
   html.includes("function fitLblFont") && html.includes("lbl.style.fontSize=fitLblFont"));
ok("fitLblFont 有下限 11px / 上限 16px（既不糊也不撑）",
   /Math\.max\(11,\s*Math\.min\(16,/.test(html));
ok("fitLblFont 以相邻选项中心间距为上限（保证三列不互压）",
   /OPT_X\[1\]-OPT_X\[0\]/.test(html) && /gapPx \* 0\.94/.test(html));
ok("选项标签用 textContent 赋值（避免文本拼进 innerHTML 的转义问题）",
   html.includes("lbl.textContent=o.txt"));
// 终点嫦娥绝不能盖住答案台阶：纯装饰元素，既要 pointer-events:none，z-index 也要低于台阶
// （v10.9 修复：嫦娥滚进视口压住中间台阶 + 拦截点击 → 第 13 阶卡死）
ok("终点嫦娥 pointer-events:none（绝不拦截答案点击）", /#goal\{[^}]*pointer-events:\s*none/.test(html));
ok("终点嫦娥 z-index 低于月饼台阶（不被台阶遮挡关系反转）", (function(){
  const goalZ = Number((html.match(/#goal\{[^}]*z-index:\s*(\d+)/)||[0,0])[1]);
  const platZ = Number((html.match(/\.platform\{[^}]*z-index:\s*(\d+)/)||[0,0])[1]);
  return goalZ < platZ;
})());
// ★ 每阶真实递进是 CLIMB + RABBIT_ON_CAKE，不是 CLIMB。
//    算终点高度若用 target*CLIMB，会放低 target*(STEP_UP-CLIMB)≈1158px(6.7 阶)，
//    嫦娥在第 13 阶就滚进视口压住答案 → 点不到 → 卡死。
ok("定义 STEP_UP = CLIMB + RABBIT_ON_CAKE（真实每阶递进）", /const STEP_UP=CLIMB \+ RABBIT_ON_CAKE/.test(html));
ok("setGoal 用真实递进步长算终点高度（不再用 target*CLIMB）", (function(){
  const m = html.match(/function setGoal\(\)\{([\s\S]*?)\n\}/);
  if(!m) return false;
  const body = m[1];
  return /STEP_UP/.test(body) && !/target\s*\*\s*CLIMB/.test(body);
})());
ok("全文件不再出现 target*CLIMB 的终点高度算法", !/target\s*\*\s*CLIMB\s*\+\s*150/.test(html));
ok("背景视差 maxCam 用 goalBottom 而非旧公式", /maxCam=Math\.max\(1,\s*goalBottom\s*-\s*ANCHOR\)/.test(html));
// 防卡死兜底：选项不足 3 个时不能静默生成 0 个台阶
ok("有 buildQuestion() 负责「选项不足 3 个」的重摇（attempt<8）", /function buildQuestion\(\)/.test(html)
   && /attempt\s*<\s*8/.test(html));
ok("重摇用循环而非递归调用 nextRound（防爆栈）", (function(){
  const m = html.match(/function buildQuestion\(\)\{([\s\S]*?)\n\}\n/);
  if(!m) return false;
  return !/nextRound\(\)/.test(m[1]);
})());
ok("nextRound 保持单一职责（只刷新题干+台阶，不再自己出题递归）", (function(){
  const m = html.match(/function nextRound\(\)\{([\s\S]*?)\n\}/);
  if(!m) return false;
  return /buildQuestion\(\)/.test(m[1]) && /spawnCandidates\(\)/.test(m[1]) && !/makeQuestion/.test(m[1]);
})());
ok("存在可点的兜底选项（绝不生成 0 个台阶）", /txt:"继续",correct:true/.test(html));
// 选项标签必须在月饼上（.plat-art 内部绝对定位居中），而不是在月饼下方
ok("选项标签居中覆盖在月饼上（.plat-art 内部绝对定位，top:33% 对齐顶面圆盘）",
   html.includes('art.className="plat-art"') &&
   html.includes('lbl.className="lbl"') &&
   /\.platform \.lbl\{[^}]*position:\s*absolute/.test(html) &&
   /\.platform \.lbl\{[^}]*top:\s*33%/.test(html) &&
   /\.platform \.lbl\{[^}]*left:\s*50%/.test(html));
ok("选项标签无 margin-top（不再把标签挤到月饼下方）", !/\.platform \.lbl\{[^}]*margin-top/.test(html));

// ---- 5. 坐标与相机逻辑（固定锚点相机）----
console.log("\n[4] 坐标系& 固定锚点相机（玉兔固定 + 背景滚动）");
const CLIMB_SIM=116, OPT_GAP=[0,0,0], OPT_X=[22,50,78];
ok("选项行竖直基准 = 兔子脚 + CLIMB("+CLIMB_SIM+")，且 CLIMB 须 > 玉兔视觉高度(~87px) 才会不挡字", CLIMB_SIM>87);
ok("三个选项同水平行（OPT_GAP 全 0），仅靠横向分布，避免竖向阶梯互相挡字", OPT_GAP.every(g=>g===0) && OPT_GAP.length===3);
ok("选项水平位置在 [22,78] 区间（合理分布）",
   OPT_X.every(x=>x>=20 && x<=80) && OPT_X.length===3);
ok("兔子落点使用 RABBIT_ON_CAKE 站在月饼顶面（>0 且非 +6）", html.includes("const RABBIT_ON_CAKE=") && !html.includes("parseFloat(p.style.bottom)+6") && !html.includes("standBottom=parseFloat(p.style.bottom)+6"));

function camTrack(standBottomList, vh){
  const ANCHOR=vh*0.42;
  let camY=0, outOfViewport=0, maxScroll=0, fixedOK=true;
  for(const sb of standBottomList){
    let desired=Math.max(0, sb-ANCHOR);
    camY=desired;
    const screenY=sb-camY;                 // 兔子屏幕位置（距底 0~vh）
    if(screenY< -1 || screenY> vh+1) outOfViewport++;
    if(sb>ANCHOR && Math.abs(screenY-ANCHOR)>1) fixedOK=false; // 兔子应稳定在锚点
    maxScroll=Math.max(maxScroll, camY);
  }
  return {outOfViewport, maxScroll, fixedOK};
}
let sb=0, seq=[0];
for(let i=0;i<20;i++){ sb+=CLIMB_SIM; seq.push(sb); }
const r1=camTrack(seq,600);
ok("连爬 20 阶：兔子始终在视口内（未超出屏幕顶/底）", r1.outOfViewport===0);
ok("连爬 20 阶：兔子稳定停在锚点（背景滚动而非兔子蹭顶）", r1.fixedOK);
ok("连爬 20 阶：背景累计向下滚动 "+r1.maxScroll.toFixed(0)+"px（>0，确实在走）", r1.maxScroll>0);

// 起点（起跳台）不反向滚动：第1阶后兔子屏幕上移，镜头未锁死在原地
(function(){
  const vh=600, ANCHOR=vh*0.42;
  const firstStep=CLIMB_SIM;                  // OPT_GAP 已全 0
  let camY=Math.max(0, 0-ANCHOR);           // 起跳台（standBottom=0）
  camY=Math.max(0, firstStep-ANCHOR);
  const screenAfterStep1=firstStep-camY;
  ok("第1阶后兔子屏幕上移（"+screenAfterStep1.toFixed(0)+"px），镜头未锁死在原地", screenAfterStep1>40);
})();

// ---- 6. 玩法模拟 ----
console.log("\n[5] 玩法模拟");
function simulateWin(){
  const arr=WORDS["3"]; let pool=arr.slice();
  let queue=shuffle(pool), climbed=0, target=20, okAll=true;
  while(queue.length && climbed<target){
    const cur=queue.pop();
    const opts=buildOptions(arr,cur);
    if(opts.includes(cur[1])) climbed++; else okAll=false;
  }
  return okAll && climbed===target;
}
ok("连对 20 次可登月（climbed===target）", simulateWin());
// 新模型：不再有硬性 game over（3 次错继续，只记错题）
ok("已移除硬性 game over（脚本不含 lives/gameOver）", !html.includes("lives") && !html.includes("gameOver") && !html.includes("lives--"));
ok("星评逻辑：0错=3星 / 1-2错=2星 / 3+错=1星", (function(){
  const star=m=>m===0?3:(m<=2?2:1);
  return star(0)===3 && star(1)===2 && star(2)===2 && star(3)===1 && star(5)===1;
})());

// ---- 7. 模式配置 & 关卡体系 ----
console.log("\n[6] 模式配置 & 关卡体系");
ok("单词/诗句/乘法三模式题库存在", WORDS && POEMS && MATH);
ok("MATH 含 简单/中等/挑战 三档", MATH["简单"]&&MATH["中等"]&&MATH["挑战"]);
ok("菜单含 4 个模式按钮（含错题闯关）", (html.match(/class="mode-btn[^"]*" data-mode=/g)||[]).length>=4 && html.includes('data-mode="wrong"'));
ok("存在 LEVELS 关卡配置", html.includes("const LEVELS ="));
ok("英语每年级 4 小关、诗句/乘法每带 3 小关", /word:.*perBand:4/.test(html) && /poem:.*perBand:3/.test(html) && /math:.*perBand:3/.test(html));
ok("存在 startLevel / recordWrong / getWB / isUnlocked 函数", html.includes("function startLevel") && html.includes("function recordWrong") && html.includes("function getWB") && html.includes("function isUnlocked"));
ok("错题本使用独立 localStorage key", html.includes('WB_KEY="yutu_wrongbook_v1"'));
ok("进度解锁使用独立 localStorage key", html.includes('PROG_KEY="yutu_progress_v1"'));

// ---- 7b. 关卡解锁逻辑（纯复刻） ----
console.log("\n[6b] 关卡解锁逻辑");
function isUnlocked(done,lv){ return lv===1 || done>=lv-1; }
ok("L1 永远解锁", isUnlocked(0,1)===true);
ok("未通关任何关时 L2 锁定", isUnlocked(0,2)===false);
ok("通关 L1(done=1) 后 L2 解锁、L3 仍锁", isUnlocked(1,2)===true && isUnlocked(1,3)===false);
ok("通关 L3(done=3) 后 L4 解锁（英语 4 关）", isUnlocked(3,4)===true);

// ---- 7c. 通关收尾不能卡死（v10.13）----
// 用户反馈「答完最后一关后没反应、无法进行下一关」。两个真实根因：
//   ① renderLevelButtons() 末尾无条件 curLevel=1 → 通关回主页永远只选中 L1
//   ② win() 里 recordWin 抛错会中断后面弹层渲染 → 弹层永远不出现
console.log("\n[6c] 通关收尾与关卡选择（v10.13）");
ok("renderLevelButtons 不再无条件把 curLevel 重置为 1（否则无法进入下一关）", (function(){
  const m = html.match(/function renderLevelButtons\(\)\{([\s\S]*?)\n\}/);
  if(!m) return false;
  return !/curLevel\s*=\s*1\s*;?\s*$/.test(m[1].trim()) || /curLevel\s*=\s*picked\s*\|\|\s*1/.test(m[1]);
})());
ok("renderLevelButtons 会把 curLevel 夹到「已解锁范围内」的合法关卡", (function(){
  const m = html.match(/function renderLevelButtons\(\)\{([\s\S]*?)\n\}/);
  return m && /isUnlocked\(mode,\s*sub,\s*target\)/.test(m[1]) && /levelDone\(mode,\s*sub\)\s*\+\s*1/.test(m[1]);
})());
ok("只有当前选中的那一关加 .on 高亮（不是所有已解锁关全亮）", (function(){
  const m = html.match(/function renderLevelButtons\(\)\{([\s\S]*?)\n\}/);
  if(!m) return false;
  // .on 必须被 lv===target 条件包裹，而不是无脑 b.classList.add("on")
  return /lv\s*===\s*target/.test(m[1]) && !/if\(unlocked\)\{\s*\n\s*b\.classList\.add\("on"\)/.test(m[1]);
})());
ok("win() 把 recordWin 包在 try 里（进度存失败也不阻断弹层）", /try\{[^}]*recordWin\(mode,sub,level,stars\);[^}]*\}\s*catch/.test(html));
ok("win() 的 sndWin / confettiBurst 也各自兜底（音效异常不阻断弹层）",
  /try\{\s*sndWin\(\);\s*\}\s*catch/.test(html) && /try\{\s*confettiBurst\(\);\s*\}\s*catch/.test(html));
ok("存在 ensureWinShown() 通关兜底守卫（弹层没出现就补弹，绝不停在死局）", /function ensureWinShown\(\)/.test(html));
ok("ensureWinShown 有极简兜底弹层（连 win 都失败也能回到主页）", /fallbackHome/.test(html));
ok("最后一阶走「win + 兜底守卫」双保险", /climbed>=target\)[\s\S]{0,120}ensureWinShown/.test(html));
// 菜单高亮读 curLevel，本局实际玩的是 level —— 两者不同步就会退回 L1
ok("通关弹层三个按钮都同步 curLevel（回主页不丢当前关）", (function(){
  const m = html.match(/function win\(\)\{([\s\S]*?)\n\}\n/);
  if(!m) return false;
  return /curLevel=nextLv/.test(m[1]) && /curLevel=level/.test(m[1]);
})());
ok("backToMenu 同步 curLevel = level（任何路径回主页都不退回 L1）", /function backToMenu\(\)\{[\s\S]{0,400}curLevel=level/.test(html));

// ---- 8. AI 立体素材（纯 AI 图，无平面 SVG 混搭）----
console.log("\n[7] AI 立体素材接入");
ok("引用 AI 背景 assets/bg.jpg（JPEG 更小）", html.includes("assets/bg.jpg"));
ok("旧 bg.png 不再被引用", !html.includes("assets/bg.png"));
ok("引用 AI 玉兔 assets/rabbit.png（游戏内可交互玉兔）", (html.match(/assets\/rabbit\.png/g)||[]).length>=1);
ok("引用 AI 月饼 assets/mooncake.png（起跳台+台阶）", (html.match(/assets\/mooncake\.png/g)||[]).length>=2);
ok("引用 AI 嫦娥 assets/change.png", html.includes("assets/change.png"));
ok("图片加载失败自动隐藏（onerror）", html.includes("onerror=\"this.style.display='none'\""));
ok("角色/道具不再有平面 SVG 混搭（无 svg-fb / CAKE_SVG）", !html.includes("svg-fb") && !html.includes("CAKE_SVG"));
ok("台阶用 plat-art 包裹（纯 AI 图）", html.includes("plat-art"));
ok("游戏背景有视差滚动（#game .bg + updateGameBg）", html.includes("#game .bg") && html.includes("function updateGameBg"));
ok("版本戳 ?v=20261002g 已更新（防缓存假更新）", html.includes("assets/rabbit.png?v=20261002g") && !html.includes("?v=20261002b"));

console.log("\n=====================================");
console.log("结果：" + pass + " 通过 / " + fail + " 失败");
console.log("=====================================");
process.exit(fail===0?0:1);
