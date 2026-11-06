// 一年级数学网站 · 无浏览器自动化测试
// 用 vm 模拟 document/window/localStorage/location，跑数据完整性 + 存储逻辑 + 路由渲染三块。
const fs = require('fs');
const vm = require('vm');
const path = __dirname + '/';

let pass = 0, fail = 0;
function ok(cond, msg) { if (cond) { pass++; } else { fail++; console.log('  ✗ ' + msg); } }

// ---------- 浏览器环境桩 ----------
const elCache = {};
function makeEl(id) {
  return {
    id, _html: '',
    classList: { _s: new Set(), add(c){this._s.add(c);}, remove(c){this._s.delete(c);}, contains(c){return this._s.has(c);} },
    set innerHTML(v){ this._html = v; }, get innerHTML(){ return this._html; },
    textContent: '', dataset: {},
    querySelectorAll(){ return []; },
    addEventListener(){},
  };
}
const docListeners = {};
const documentStub = {
  getElementById(id){ return elCache[id] || (elCache[id] = makeEl(id)); },
  addEventListener(t, fn){ (docListeners[t] = docListeners[t] || []).push(fn); },
};

// 语音桩：刻意混入 macOS 真实存在的卡通/角色语音（Eddy/Grandma），
// 用来验证 pickZhVoice 不会误选它们（早期写法就是取第一个，结果选中 Eddy）
const ALL_VOICES = [
  { lang: 'zh-CN', name: 'Eddy (中文（中国大陆）)', voiceURI: 'eddy-zh' },
  { lang: 'zh-CN', name: 'Grandma (中文（中国大陆）)', voiceURI: 'grandma-zh' },
  { lang: 'zh-CN', name: 'Tingting', voiceURI: 'tingting-zh' },
  { lang: 'zh-CN', name: 'Google 普通话（中国大陆）', voiceURI: 'google-zh' },
  { lang: 'en-US', name: 'Samantha', voiceURI: 'samantha-en' },
];
const spoken = [];
function Utterance(text){ this.text = String(text||''); this.lang=''; this.rate=1; this.pitch=1; this.voice=null; this.volume=1; }
const synthStub = {
  speaking: false,
  getVoices(){ return ALL_VOICES; },
  cancel(){},
  speak(u){ spoken.push({ text:u.text, lang:u.lang, rate:u.rate, pitch:u.pitch, voice:u.voice?u.voice.name:null }); this.speaking = true; },
  addEventListener(){},
};
const _ls = {};
const localStorageStub = {
  getItem(k){ return (k in _ls) ? _ls[k] : null; },
  setItem(k,v){ _ls[k] = String(v); },
  removeItem(k){ delete _ls[k]; },
};
const hashListeners = [];
const locationStub = { _hash: '', get hash(){ return this._hash; },
  set hash(v){ this._hash = v; hashListeners.forEach(fn => fn()); } };
const windowStub = {};
const sandbox = {
  console,
  document: documentStub,
  localStorage: localStorageStub,
  location: locationStub,
  history: { back(){} },
  scrollTo(){},
  // 短延迟同步执行（朗读延迟 40ms 要生效），长延迟忽略（避免题目自动推进）
  setTimeout(fn, ms){ if (!ms || ms < 100) { try { fn(); } catch (e) {} } return 0; },
  clearTimeout(){},
  speechSynthesis: synthStub,
  SpeechSynthesisUtterance: Utterance,
  window: windowStub,
};
windowStub.addEventListener = (t, fn) => { if (t === 'hashchange') hashListeners.push(fn); };
windowStub.scrollTo = function(){};
windowStub.speechSynthesis = synthStub;                 // 代码读 window.speechSynthesis
windowStub.SpeechSynthesisUtterance = Utterance;        // 代码读 window.SpeechSynthesisUtterance
sandbox.window = windowStub;
function resetSpoken(){ spoken.length = 0; }
vm.createContext(sandbox);

function load(file){ vm.runInContext(fs.readFileSync(path + file, 'utf8'), sandbox, { filename: file }); }

// ---------- 1. 加载脚本 ----------
try { load('data.js'); load('store.js'); load('app.js'); ok(true,'三脚本加载无异常'); }
catch (e) { ok(false, '脚本加载抛错: ' + e.message); console.log(e.stack); }

const UNITS = windowStub.UNITS;
const Store = windowStub.Store;

// ---------- 2. 数据完整性 ----------
ok(Array.isArray(UNITS) && UNITS.length === 9, '单元数应为 9，实为 ' + (UNITS && UNITS.length));

const SHAPE_CN = { cuboid:'长方体', cube:'正方体', cylinder:'圆柱', sphere:'球' };
const VALID_DEMO = ['count','compare','shape','calc','clock','position'];
// 位置题可用的实物（必须有图标，否则会退化成通用圆点）
const NOUN_KEYS = ['苹果','香蕉','书','铅笔','小猫','小狗','桌子','鞋子','星星','心','小棒','球'];

UNITS.forEach(u => {
  const tag = '单元' + u.id;
  ok(u.id >= 1 && u.id <= 9, tag + ' id 越界');
  ok(typeof u.name === 'string' && u.name.length, tag + ' 缺名称');
  ok(typeof u.sub === 'string' && u.sub.length, tag + ' 缺副标题');
  ok(/^#[0-9A-Fa-f]{6}$/.test(u.color), tag + ' 颜色非法: ' + u.color);
  ok(Array.isArray(u.lessons) && u.lessons.length >= 2, tag + ' 讲解应≥2个');
  ok(u.game && Array.isArray(u.game.questions) && u.game.questions.length >= 1, tag + ' 缺小游戏');
  ok(Array.isArray(u.quiz) && u.quiz.length >= 1, tag + ' 缺测试');

  u.lessons.forEach((l, i) => {
    ok(VALID_DEMO.includes(l.demo.type), tag + ' 讲解' + i + ' demo.type 非法: ' + l.demo.type);
    if (l.demo.type === 'position') {
      ok(Array.isArray(l.demo.items) && l.demo.items.length === 2, tag + ' 讲解' + i + ' position 缺 items');
      if (l.demo.items) ok(l.demo.items.every(n => NOUN_KEYS.includes(n)), tag + ' 讲解' + i + ' 物体无图标: ' + l.demo.items.join('/'));
    }
  });

  function checkQ(q, where) {
    ok(Array.isArray(q.options) && q.options.length >= 2, where + ' 选项应≥2');
    ok(Number.isInteger(q.answer) && q.answer >= 0 && q.answer < q.options.length, where + ' answer 下标越界');
    let expected;
    if (q.type === 'count') {
      ok(['star','apple','heart','stick','circle'].includes(q.shape), where + ' count 图形非法: ' + q.shape);
      ok(Number.isFinite(q.count) && q.count > 0, where + ' count 数量非法');
      expected = String(q.count);
    } else if (q.type === 'compare') {
      ok(Number.isFinite(q.a) && Number.isFinite(q.b), where + ' compare 数量非法');
      expected = q.a > q.b ? '左边多' : (q.b > q.a ? '右边多' : '一样多');
    } else if (q.type === 'shape') {
      if (q.shapeKey) expected = SHAPE_CN[q.shapeKey];
      else expected = (q.shapes && q.shapes[0]) || null;
      ok(expected, where + ' shape 缺图形定义');
    } else if (q.type === 'calc') {
      ok(q.op === '+' || q.op === '-', where + ' calc 运算符非法: ' + q.op);
      expected = String(q.op === '+' ? q.a + q.b : q.a - q.b);
    } else if (q.type === 'clock') {
      ok(q.hour >= 1 && q.hour <= 12, where + ' clock 小时非法: ' + q.hour);
      expected = q.hour + '时';
    } else if (q.type === 'position') {
      ok(['上','下','左','右','前','后'].includes(q.dir), where + ' position 方向非法: ' + q.dir);
      ok(Array.isArray(q.items) && q.items.length === 2, where + ' position 缺 items（图形会退化成圆点）');
      if (q.items) {
        ok(q.items.every(n => NOUN_KEYS.includes(n)), where + ' position 物体无图标: ' + q.items.join('/'));
        ok(String(q.q || '').includes(q.items[0]) && String(q.q || '').includes(q.items[1]),
          where + ' position 题面与图形物体不一致: 题=' + q.q + ' 图=' + q.items.join('/'));
      }
      expected = q.dir;
    } else { ok(false, where + ' 未知 type: ' + q.type); }
    ok(expected !== undefined && String(q.options[q.answer]) === String(expected),
      where + ' 正确答案不匹配: 选项[' + q.answer + ']=' + q.options[q.answer] + ' 期望=' + expected);
  }
  u.game.questions.forEach((q, i) => checkQ(q, tag + ' 游戏题' + i));
  u.quiz.forEach((q, i) => checkQ(q, tag + ' 测试题' + i));
});

// ---------- 3. 存储逻辑 ----------
_ls['pbl_math_g1_v1'] = undefined; delete _ls['pbl_math_g1_v1'];
ok(Object.keys(Store.getProgress()).length === 0, '初始进度应为空');
Store.markStudied(3);
ok(Store.getProgress()[3] && Store.getProgress()[3].studied === true, 'markStudied 生效');
Store.recordQuiz(3, 2, 3);
let p3 = Store.getProgress()[3];
ok(p3.quizTotal === 3 && p3.quizCorrect === 2, 'recordQuiz 累计正确');
Store.addWrong(3, 'q文本', '错答', '正答');
ok(Store.getWrongs().length === 1, 'addWrong 入库');
let st = Store.stats();
ok(st.totalUnits === 9, 'stats.totalUnits=9');
ok(st.studiedCount === 1, 'stats.studiedCount=1');
ok(st.list[2].rate === Math.round(2/3*100), 'stats 正确率计算: ' + st.list[2].rate);
// 薄弱单元：只学了第3单元，应取第3单元（唯一有测试记录）
ok(st.weak && st.weak.id === 3, '薄弱单元应是有测试记录的第3单元，实为 ' + (st.weak && st.weak.id));
Store.clearWrongs();
ok(Store.getWrongs().length === 0, 'clearWrongs 生效');

// 验证“只玩游戏没测试”不再被误判薄弱
_ls['pbl_math_g1_v1'] = undefined; delete _ls['pbl_math_g1_v1'];
Store.markStudied(1); Store.markStudied(2); // 只标记学过，无测试
let st2 = Store.stats();
ok(st2.weak === null, '修复后：只玩游戏没测试时 weak 应为 null（不再误判）');

// ---------- 4. 路由渲染冒烟 ----------
function visit(hash){ locationStub.hash = hash; return elCache['app'].innerHTML; }
let threw = null;
try {
  ok(visit('').length > 0, '首页渲染非空');
  ok(visit('#/map').length > 0, '知识地图渲染非空');
  ok(visit('#/units').length > 0, '单元学习列表非空');
  ok(visit('#/units/explain').length > 0, '图文讲解入口非空');
  ok(visit('#/units/game').length > 0, '闯关小游戏入口非空');
  ok(visit('#/units/quiz').length > 0, '单元测试入口非空');
  ok(visit('#/unit/1').length > 0, '单元 hub 非空');
  ok(visit('#/wrong').length > 0, '错题本非空');
  // 错题重做：有错题应渲染首题；无错题应回错题本且不报错
  Store.addWrong(1, '图里有几个？', '2', '3');
  ok(visit('#/wrong/practice').length > 0, '错题重做首题渲染');
  Store.clearWrongs();
  ok(visit('#/wrong/practice').length > 0, '无错题重做不报错');
  // 语音接口已暴露（供按钮调用）
  ok(typeof windowStub.toggleVoice === 'function', 'toggleVoice 已暴露');
  ok(typeof windowStub.reread === 'function', 'reread 已暴露');
  ok(typeof windowStub.tryVoice === 'function', 'tryVoice 已暴露');
  ok(typeof windowStub.resetVoice === 'function', 'resetVoice 已暴露');

  // ---------- 语音选择：必须避开卡通/角色语音 ----------
  const BAD_ZH = ['Eddy', 'Grandma'];
  resetSpoken();
  windowStub.speak('图里有几个苹果');
  ok(spoken.length >= 1, '读题确实调用了 speechSynthesis.speak');
  ok(spoken.every(s => s.voice === 'Tingting'), '中文应优先选中真人语音 Tingting，实为 ' + JSON.stringify([...new Set(spoken.map(s => s.voice))]));
  ok(spoken.every(s => BAD_ZH.indexOf(s.voice) < 0), '绝不能选中卡通角色语音 Eddy/Grandma');
  ok(spoken.every(s => s.pitch === 1), '不做变声（pitch=1），越接近原声越清楚');
  ok(spoken.every(s => s.lang === 'zh-CN'), '中文内容按 zh-CN 朗读');

  // 换声音面板
  visit('#/voice');
  const vpHtml = elCache['app'].innerHTML;
  ok(vpHtml.length > 0, '换声音面板可渲染');
  ok(vpHtml.includes('Tingting'), '面板列出 Tingting');
  ok(!vpHtml.includes('Eddy') && !vpHtml.includes('Grandma'), '面板已过滤卡通角色语音');
  ok(!vpHtml.includes('Samantha'), '中文站面板不列英语语音');

  // 手动选择 + 恢复默认
  localStorageStub.setItem('pbl_math_g1_voice_uri', 'google-zh');
  resetSpoken(); windowStub.speak('测试');
  ok(spoken.some(s => s.voice === 'Google 普通话（中国大陆）'), '手动选择的声音生效');
  localStorageStub.removeItem('pbl_math_g1_voice_uri');
  resetSpoken(); windowStub.speak('测试');
  ok(spoken.every(s => s.voice === 'Tingting'), '恢复默认后回到 Tingting');
  ok(visit('#/parent').length > 0, '家长中心非空');
  for (let id = 1; id <= 9; id++) {
    ok(visit('#/learn/' + id).length > 0, '讲解页 单元' + id + ' 非空');
    ok(visit('#/game/' + id).length > 0, '小游戏 单元' + id + ' 首题渲染');
    ok(visit('#/quiz/' + id).length > 0, '测试 单元' + id + ' 首题渲染');
  }
  // 图形实际渲染内容校验：位置题必须画出真实物体，不能是通用圆点
  visit('#/game/2');
  let g2 = elCache['qfig']._html;
  ok(g2.includes('苹果') && g2.includes('香蕉'), '游戏题图形应画出苹果/香蕉（非通用圆点）');
  ok(!g2.includes('甲'), '游戏题图形不应再出现占位圆点“甲”');
  visit('#/quiz/2');
  let z2 = elCache['qfig']._html;
  ok(z2.includes('桌子') && z2.includes('鞋子'), '测试题图形应画出桌子/鞋子');
  visit('#/learn/2');
  let l2 = elCache['fig-上和下']._html;
  ok(l2.includes('桌子') && l2.includes('鞋子'), '讲解图形应画出桌子/鞋子');

  // 非法单元 id：应重定向首页
  locationStub.hash = '#/learn/999';
  ok(visit('').length > 0, '非法单元 id 重定向首页');
} catch (e) { threw = e; }
ok(!threw, '路由渲染全程无异常' + (threw ? ': ' + threw.message : ''));
if (threw) console.log(threw.stack);

// ---------- 结果 ----------
console.log('\n==== 测试结果 ====');
console.log('通过 ' + pass + ' / 失败 ' + fail);
process.exit(fail ? 1 : 0);
