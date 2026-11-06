// 五年级英语网站 · 无浏览器自动化测试
// 复用数学站同款套路：Node vm 桩 → 数据完整性 + 存储逻辑 + 路由渲染 + 图形内容校验
const fs = require('fs'), vm = require('vm');
const path = __dirname + '/';

let pass = 0, fail = 0;
function ok(c, m) { if (c) pass++; else { fail++; console.log('  ✗ ' + m); } }

const elCache = {};
function makeEl(id) {
  return {
    id, _html: '',
    classList: { _s: new Set(), add(c){this._s.add(c);}, remove(c){this._s.delete(c);}, contains(c){return this._s.has(c);} },
    set innerHTML(v){ this._html = v; }, get innerHTML(){ return this._html; },
    textContent: '', dataset: {}, style: {},
    querySelectorAll(){ return []; }, addEventListener(){}, appendChild(){},
  };
}
const docListeners = {};
const documentStub = {
  getElementById(id){ return elCache[id] || (elCache[id] = makeEl(id)); },
  body: {}, createElement(){ return makeEl('tmp'); },
  addEventListener(t, fn){ (docListeners[t] = docListeners[t] || []).push(fn); },
};
const _ls = {};
const localStorageStub = { getItem(k){ return (k in _ls) ? _ls[k] : null; }, setItem(k,v){ _ls[k] = String(v); }, removeItem(k){ delete _ls[k]; } };
const hashListeners = [];
const locationStub = { _hash: '', get hash(){ return this._hash; }, set hash(v){ this._hash = v; hashListeners.forEach(f => f()); } };
const windowStub = {};

// 语音桩：记录每一次真正被送进 speechSynthesis 的朗读请求
const spoken = [];
// 贴近真实的语音清单：音效语音在前（模拟 macOS 列表顺序），真人语音在后
const ALL_VOICES = [
  { lang: 'en-US', name: 'Bells',       voiceURI: 'com.apple.speech.synthesis.voice.bells' },
  { lang: 'en-US', name: 'Bahh',        voiceURI: 'com.apple.speech.synthesis.voice.bahh' },
  { lang: 'en-US', name: 'Bad News',    voiceURI: 'com.apple.speech.synthesis.voice.badnews' },
  { lang: 'en-US', name: 'Albert',      voiceURI: 'com.apple.speech.synthesis.voice.albert' },
  { lang: 'zh-CN', name: 'Eddy (中文（中国大陆）)', voiceURI: 'eddy-zh' },
  { lang: 'zh-CN', name: 'Grandma (中文（中国大陆）)', voiceURI: 'grandma-zh' },
  { lang: 'en-US', name: 'Google US English', voiceURI: 'google-en-us' },
  { lang: 'en-US', name: 'Samantha',    voiceURI: 'com.apple.speech.synthesis.voice.samantha' },
  { lang: 'en-US', name: 'Daniel',      voiceURI: 'com.apple.speech.synthesis.voice.daniel' },
  { lang: 'zh-CN', name: 'Tingting',    voiceURI: 'com.apple.speech.synthesis.voice.tingting' },
  { lang: 'zh-CN', name: 'Google 普通话（中国大陆）', voiceURI: 'google-zh-cn' },
];
function Utterance(text) { this.text = String(text); this.lang = ''; this.rate = 1; this.voice = null; this.volume = 1; }
const synthStub = {
  speaking: false,
  _cancel: 0,
  // 刻意混入 macOS/Chrome 真实存在的「音效语音」和低质角色语音，
  // 用来验证 pickVoice 不会误选它们（早期写法就是取第一个，结果选中 Bells）
  getVoices(){ return ALL_VOICES; },
  cancel(){ this._cancel++; },
  speak(u){ spoken.push({ text: u.text, lang: u.lang, rate: u.rate, voice: u.voice ? u.voice.name : null }); this.speaking = true; },
  addEventListener(){},
};
windowStub.speechSynthesis = synthStub;
windowStub.SpeechSynthesisUtterance = Utterance;   // 代码走 window.SpeechSynthesisUtterance，必须挂在 window 上

// 本地真人发音桩：记录每一次播放。
// play() 之后刻意把 currentTime 推到 1.5（模拟「这条已经播完」），
// 这样如果代码忘了在播放前把播放头拉回 0，第二次点同一个词的断言就会失败——
// 正是用户反馈的「有的点了读不出来」的真实成因。
const played = [];      // 仅 src（兼容旧断言）
const playLog = [];     // 详细：src + 起播时的播放头位置 + 播放前是否先暂停
let failNextAudio = false;
// 伪 Promise：让 reject 能同步发生，测试不用等微任务
function P() { this._ok = null; this._fail = null; }
P.prototype.then = function (ok, fail) { this._ok = ok; this._fail = fail; return this; };
P.prototype.catch = function (fail) { this._fail = fail; return this; };
P.prototype._resolve = function () { if (this._ok) this._ok(); };
P.prototype._reject = function () { if (this._fail) this._fail(); };

function AudioStub() {
  this._src = ''; this.onerror = null; this.onplaying = null;
  this.currentTime = 0; this._pausedBefore = false; this._pending = null;
  var self = this;
  // 真实浏览器行为：给正在播放的元素换 src，会中断上一条，
  // 它那个 play() 的 promise 会以 AbortError reject —— 连点串音就是这么来的
  Object.defineProperty(this, 'src', {
    get: function () { return self._src; },
    set: function (v) {
      if (self._src && self._src !== v && self._pending) {
        var p = self._pending; self._pending = null; p._reject();
      }
      self._src = v;
    },
  });
}
AudioStub.prototype.pause = function () { this._pausedBefore = true; };
AudioStub.prototype.play = function () {
  played.push(this._src);
  playLog.push({ src: this._src, currentTime: this.currentTime, pausedBefore: this._pausedBefore });
  this._pausedBefore = false;
  if (failNextAudio) { failNextAudio = false; if (this.onerror) this.onerror(); return new P(); }
  var p = new P();
  this._pending = p;
  this.currentTime = 1.5;                 // 模拟这条播完了，用来复现「第二次点没声音」
  return p;
};
// 手动模拟「起播成功」事件（默认不自动触发，这样才能测出没起播时的兜底）
AudioStub.prototype._flushPlaying = function () { if (this.onplaying) { try { this.onplaying(); } catch (e) {} } };
windowStub.Audio = AudioStub;
function resetPlayed() { played.length = 0; playLog.length = 0; }
function resetAll() { resetSpoken(); resetPlayed(); }

const sandbox = {
  console, document: documentStub, localStorage: localStorageStub, location: locationStub,
  history: { back(){} }, scrollTo(){}, clearTimeout(){},
  // 短延迟同步执行（朗读延迟 40ms 要生效），长延迟忽略（避免题目自动推进）
  setTimeout(fn, ms){ if (!ms || ms < 100) { try { fn(); } catch (e) {} } return 0; },
  SpeechSynthesisUtterance: Utterance,
  window: windowStub,
};
windowStub.addEventListener = (t, fn) => { if (t === 'hashchange') hashListeners.push(fn); };
windowStub.scrollTo = () => {};
sandbox.Audio = AudioStub;                          // 代码里用的是裸 Audio
vm.createContext(sandbox);
function resetSpoken(){ spoken.length = 0; }
// 模拟点击一个带 data-say 的按钮（走 app.js 的事件委托）
function clickSay(text, lang) {
  const b = { getAttribute: k => (k === 'data-say' ? text : (k === 'data-lang' ? lang : null)) };
  (docListeners.click || []).forEach(fn => fn({ target: { closest: () => b } }));
}

try {
  ['audio/list.js','data.js','store.js','app.js'].forEach(f => vm.runInContext(fs.readFileSync(path + f, 'utf8'), sandbox, { filename: f }));
  ok(true, '三脚本加载无异常');
} catch (e) { ok(false, '脚本加载抛错: ' + e.message); console.log(e.stack); }

const UNITS = windowStub.UNITS, Store = windowStub.Store;

// ---------- 1. 数据与词汇完整性 ----------
ok(Array.isArray(UNITS) && UNITS.length === 6, '单元数应为 6，实为 ' + (UNITS && UNITS.length));

UNITS.forEach(u => {
  const tag = 'Unit' + u.id;
  ok(u.id >= 1 && u.id <= 6, tag + ' id 越界');
  ok(typeof u.cn === 'string' && u.cn.length, tag + ' 缺中文单元名');
  ok(typeof u.name === 'string' && u.name.length, tag + ' 缺英文单元名');
  ok(/^#[0-9A-Fa-f]{6}$/.test(u.color), tag + ' 颜色非法: ' + u.color);
  ok(Array.isArray(u.words) && u.words.length >= 8, tag + ' 词汇应≥8个，实为 ' + (u.words && u.words.length));
  ok(Array.isArray(u.lessons) && u.lessons.length >= 2, tag + ' 讲解应≥2个');
  ok(u.game && Array.isArray(u.game.questions) && u.game.questions.length >= 1, tag + ' 缺小游戏');
  ok(u.game.questions.length === 10, tag + ' 单词小游戏应为 10 关，实为 ' + u.game.questions.length);
  const gTypes = new Set(u.game.questions.map(q => q.type));
  ok(gTypes.has('listen') && gTypes.has('spell') && gTypes.has('word') && gTypes.has('w2c'), tag + ' 小游戏应混合 4 种题型，实为 ' + [...gTypes].join('/'));
  ok(Array.isArray(u.quiz) && u.quiz.length >= 1, tag + ' 缺测试');

  // 词汇表：英文非空、有中文、英文不重复
  const ens = u.words.map(w => w.en);
  ok(ens.every(e => typeof e === 'string' && /^[A-Za-z][A-Za-z \-']*$/.test(e)), tag + ' 词汇含非法英文: ' + ens.filter(e => !/^[A-Za-z][A-Za-z \-']*$/.test(e)));
  ok(u.words.every(w => typeof w.cn === 'string' && w.cn.length), tag + ' 词汇缺中文');
  ok(new Set(ens).size === ens.length, tag + ' 词汇英文重复');

  // 讲解 demo
  u.lessons.forEach((l, i) => {
    ok(['word','sentence'].includes(l.demo && l.demo.type), tag + ' 讲解' + i + ' demo.type 非法');
    if (l.demo.type === 'word') {
      ok(ens.includes(l.demo.en), tag + ' 讲解' + i + ' demo 单词不在词汇表: ' + l.demo.en);
    }
  });

  function cnOf(en) { const w = u.words.find(x => x.en === en); return w ? w.cn : null; }

  function checkQ(q, where) {
    ok(['word','w2c','listen','spell'].includes(q.type), where + ' 未知题型: ' + q.type);
    if (q.type === 'spell') {
      ok(typeof q.en === 'string' && q.en.length, where + ' spell 缺 en');
      ok(ens.includes(q.en), where + ' spell 单词不在词汇表: ' + q.en);
      ok(typeof q.cn === 'string' && q.cn.length, where + ' spell 缺中文提示');
      const real = cnOf(q.en);
      ok(real === q.cn, where + ' spell 中文与词汇表不一致: 题=' + q.cn + ' 表=' + real);
      ok(typeof q.q === 'string' && q.q.length, where + ' spell 缺题面');
      return;
    }
    ok(Array.isArray(q.options) && q.options.length >= 2, where + ' 选项应≥2');
    ok(Number.isInteger(q.answer) && q.answer >= 0 && q.answer < q.options.length, where + ' answer 下标越界');
    ok(ens.includes(q.en), where + ' 题目单词不在词汇表: ' + q.en);
    // word / listen 题：选项是英文，正确项必须等于该单词
    if (q.type === 'word' || q.type === 'listen') {
      ok(String(q.options[q.answer]) === String(q.en),
        where + ' 正确项应为该单词: 选项=' + q.options[q.answer] + ' 期望=' + q.en);
    }
    // w2c 题：选项是中文，正确项必须等于词汇表里的中文释义
    if (q.type === 'w2c') {
      const real = cnOf(q.en);
      ok(real !== null && String(q.options[q.answer]) === real,
        where + '（w2c）正确项应等于词汇表中文: 选项=' + q.options[q.answer] + ' 期望=' + real);
    }
    if (q.type === 'listen') {
      ok(String(q.q || '').indexOf('听') >= 0, where + ' 听力题题面应提示“听发音”');
    }
  }
  u.game.questions.forEach((q, i) => checkQ(q, tag + ' 游戏题' + i));
  u.quiz.forEach((q, i) => checkQ(q, tag + ' 测试题' + i));
  // 每单元至少一道拼写题（英语必须练拼写）
  ok(u.quiz.some(q => q.type === 'spell'), tag + ' 测试应至少含 1 道拼写题');
});

// ---------- 1.5 词汇配图（AI 生成插画）----------
const WI = windowStub.WORD_IMAGES || {};
const allEns = UNITS.reduce((a, u) => a.concat(u.words.map(w => w.en)), []);
ok(Object.keys(WI).length >= 20, 'WORD_IMAGES 条目应≥20，实为 ' + Object.keys(WI).length);
Object.keys(WI).forEach(en => {
  const p = WI[en];
  ok(allEns.includes(en), '配图键必须是词汇表里存在的单词: ' + en);
  ok(/^img\/[a-z0-9]+\.jpg$/.test(p), '配图路径格式应为 img/xxx.jpg: ' + p);
  ok(fs.existsSync(path + p), '配图文件真实存在: ' + p);
});
UNITS.forEach(u => {
  const n = u.words.filter(w => WI[w.en]).length;
  ok(n >= 3, 'Unit' + u.id + ' 至少 3 个词有配图，实为 ' + n);
});

// ---------- 1.5 本地真人发音 ----------
const AL = windowStub.AUDIO_LIST || {};
function slugOf(s){ return String(s).toLowerCase().trim().replace(/[^a-z0-9]+/g,'_').replace(/^_+|_+$/g,''); }
ok(Object.keys(AL).length >= 60, 'AUDIO_LIST 条目应≥60，实为 ' + Object.keys(AL).length);
Object.keys(AL).forEach(k => {
  ok(fs.existsSync(path + 'audio/' + k + '.mp3'), '发音文件真实存在: audio/' + k + '.mp3');
});
// 词汇表里每个词都应能对上本地发音（音色统一，不依赖设备）
const missing = allEns.filter(en => !AL[slugOf(en)]);
ok(missing.length === 0, '每个词汇都有本地真人发音，缺失: ' + (missing.join(',') || '无'));

// ---------- 2. 存储逻辑 ----------
delete _ls['pbl_en_g5_v1'];
ok(Object.keys(Store.getProgress()).length === 0, '初始进度为空');
Store.markStudied(2);
ok(Store.getProgress()[2].studied === true, 'markStudied 生效');
Store.recordQuiz(2, 2, 3);
ok(Store.getProgress()[2].quizTotal === 3 && Store.getProgress()[2].quizCorrect === 2, 'recordQuiz 累计');
Store.addWrong(2, '“游泳”英文是？', 'swim', 'cook');
ok(Store.getWrongs().length === 1, 'addWrong 入库');
let st = Store.stats();
ok(st.totalUnits === 6, 'stats.totalUnits=6');
ok(st.studiedCount === 1, 'stats.studiedCount=1');
ok(st.list[1].rate === Math.round(2/3*100), 'stats 正确率: ' + st.list[1].rate);
ok(st.weak && st.weak.id === 2, '薄弱单元应是有测试记录的 Unit2');
Store.clearWrongs();
ok(Store.getWrongs().length === 0, 'clearWrongs 生效');
delete _ls['pbl_en_g5_v1'];
Store.markStudied(1); Store.markStudied(3);
ok(Store.stats().weak === null, '只学不测时薄弱单元应为 null（不误判）');

// ---------- 3. 路由渲染冒烟 + 图形内容 ----------
function visit(h) { locationStub.hash = h; return elCache['app'].innerHTML; }
let threw = null;
try {
  ok(visit('').length > 0, '首页渲染');
  ok(visit('#/map').length > 0, '闯关地图渲染');
  ok(visit('#/units').length > 0, '单元学习列表');
  ok(visit('#/units/explain').length > 0, '图文讲解入口');
  ok(visit('#/units/game').length > 0, '小游戏入口');
  ok(visit('#/units/quiz').length > 0, '单元测试入口');
  ok(visit('#/unit/1').length > 0, '单元 hub');
  ok(visit('#/wrong').length > 0, '错题本');
  ok(visit('#/parent').length > 0, '家长中心');
  for (let id = 1; id <= 6; id++) {
    ok(visit('#/learn/' + id).length > 0, '讲解 Unit' + id);
    ok(visit('#/game/' + id).length > 0, '小游戏 Unit' + id + ' 首题');
    ok(visit('#/quiz/' + id).length > 0, '测试 Unit' + id + ' 首题');
  }
  // 讲解页应渲染出真实词汇（不是空壳）
  visit('#/learn/1');
  const learn1 = elCache['app'].innerHTML;
  ok(learn1.includes('kind') && learn1.includes('亲切的'), '讲解页渲染出真实词汇 kind/亲切的');
  ok(learn1.includes('🔊'), '讲解页含发音按钮');
  // 题型渲染正确性（首题内容以 data 为准，题目是随机生成的，不能写死词）
  visit('#/game/1');
  const g1q = UNITS[0].game.questions[0];
  const g1cn = (UNITS[0].words.find(w => w.en === g1q.en) || {}).cn || '';
  const g1 = elCache['qfig'].innerHTML;
  ok(g1q.type === 'word' && g1.includes(g1cn), '中→英题图区显示中文（' + g1q.en + '→' + g1cn + '）');
  visit('#/quiz/1');   // 首题 word
  ok(elCache['qfig'].innerHTML.length > 0, '测试题图区非空');
  // 拼写题：应渲染输入框
  visit('#/quiz/1');
  // 拼写题在 quiz 第2题，直接靠路由取不到；改为校验 quiz 数据含 spell（已在第1部分校验）
  // 错题重做
  Store.addWrong(1, '“亲切的”英文是？', 'strict', 'kind');
  ok(visit('#/wrong/practice').length > 0, '错题重做首题渲染');
  Store.clearWrongs();
  ok(visit('#/wrong/practice').length > 0, '无错题重做不报错');
  ok(typeof windowStub.toggleVoice === 'function', 'toggleVoice 已暴露');
  ok(typeof windowStub.sayEn === 'function', 'sayEn 已暴露');
  ok(typeof windowStub.sayZh === 'function', 'sayZh 已暴露（中文朗读）');
  ok(typeof windowStub.replay === 'function', 'replay 已暴露（再读一次）');

  // 配图真的渲染进页面
  const imgCount = (learn1.match(/<img /g) || []).length;
  ok(imgCount >= 4, 'Unit1 词汇表应渲染出配图（Unit1 有4张），实为 ' + imgCount);
  ok(learn1.includes('img/kind.jpg'), '讲解页含 kind 的配图路径');
  ok(elCache['fig-0'].innerHTML.includes('<img '), '讲解示例图区渲染出配图');
  ok(learn1.includes('data-say="kind"'), '词汇表发音按钮用 data-say 绑定（可读单词）');
  ok(learn1.includes('再读') || learn1.includes('读这句英文'), '讲解页含朗读入口');
  ok(learn1.includes('class="read-sentence"'), '句型讲解含“读这句英文”按钮');

  // 题目配图 + 每题朗读入口
  visit('#/game/1');
  const g1html = elCache['app'].innerHTML;
  ok(elCache['qfig'].innerHTML.includes('<img '), '中→英题图区含配图');
  ok(g1html.includes('q-speak'), '每题都有“再读一次”按钮');

  // 安全红线：中→英（word）题不能出现“读正确单词”的按钮，否则等于直接报答案
  ok(!g1html.includes('data-say="' + g1q.en + '"'), '中→英首题（' + g1q.en + '）不得暴露读音按钮');
  // 听力题的大喇叭（静态校验源码，路由只渲染首题、覆盖不到 listen）
  const appSrc = fs.readFileSync(path + 'app.js', 'utf8');
  ok(/play-big[^>]*data-say/.test(appSrc), '听力题大喇叭带发音绑定');
  // 拼写题也应配图（静态校验源码，路由停在首题覆盖不到）
  ok(/'spell'[\s\S]{0,220}imgBox/.test(appSrc), '拼写题渲染含配图');
  // CSS 类名必须与 app.js 使用的一致，防止“有 HTML 没样式”的静默失效
  const cssSrc = fs.readFileSync(path + 'style.css', 'utf8');
  ['word-img', 'fig-img', 'q-speak', 'read-sentence'].forEach(c => {
    ok(appSrc.includes(c), 'app.js 使用样式类 ' + c);
    ok(cssSrc.includes('.' + c), 'style.css 定义样式类 .' + c);
  });
  ok(appSrc.includes("q.type === 'listen') lastSpeak"), '听力题保留自动播放');
  ok(/q-speak/.test(appSrc) && appSrc.includes('replay()'), '每题都提供“再读一次”');
  locationStub.hash = '#/learn/999';
  ok(visit('').length > 0, '非法单元重定向首页');
} catch (e) { threw = e; }
ok(!threw, '路由渲染全程无异常' + (threw ? ': ' + threw.message : ''));
if (threw) console.log(threw.stack);

// ---------- 4. 语音（TTS）行为：到底有没有真的朗读 ----------
ok(typeof windowStub.tryVoice === 'function', 'tryVoice（试听自检）已暴露');
visit('');
ok(elCache['app'].innerHTML.includes('试听'), '首页含“试听一下”入口');
ok((docListeners.click || []).length >= 1, '已注册发音事件委托');

// 中→英题：读中文题干，且绝不读答案（跟着首题数据走，不写死词）
resetSpoken();
visit('#/game/1');
const g1q2 = UNITS[0].game.questions[0];
const g1cn2 = (UNITS[0].words.find(w => w.en === g1q2.en) || {}).cn || '';
ok(spoken.length >= 1, '进题目会自动朗读（确实调用了 speechSynthesis.speak）');
ok(spoken.every(s => s.text !== g1q2.en), '中→英题不得朗读答案单词 ' + g1q2.en);
ok(g1q2.type === 'word' && spoken.some(s => s.lang === 'zh-CN' && s.text.includes(g1cn2)), '中→英题用中文读题干（' + g1cn2 + '）');

// 临时替换首题，覆盖路由走不到的 w2c / listen / spell
const u1 = UNITS[0], saved0 = u1.game.questions[0];
u1.game.questions[0] = { type: 'w2c', en: 'kind', q: 'kind 是什么意思？', options: ['亲切的', '严格的', '害羞的'], answer: 0 };
resetAll(); visit('#/game/1');
ok(played.some(s => /audio\/kind\.mp3$/.test(s)), '英→中题朗读英文单词（优先本地真人发音）');
u1.game.questions[0] = { type: 'listen', en: 'funny', q: '听发音，选出你听到的单词', options: ['funny', 'happy', 'sunny'], answer: 0 };
resetAll(); visit('#/game/1');
ok(played.some(s => /audio\/funny\.mp3$/.test(s)), '听力题自动朗读英文单词（本地真人发音，音质稳定）');
u1.game.questions[0] = { type: 'spell', en: 'polite', cn: '有礼貌的', q: '根据中文拼写单词' };
resetSpoken(); visit('#/game/1');
ok(spoken.every(s => s.text !== 'polite'), '拼写题不得朗读答案单词 polite');
ok(spoken.some(s => s.lang === 'zh-CN'), '拼写题读中文题干');
u1.game.questions[0] = saved0;   // 还原，别影响后面的用例

// 点 🔊 按钮（事件委托）
resetAll(); clickSay('swim', 'en-US');
ok(played.some(s => /audio\/swim\.mp3$/.test(s)), '点击 🔊 用本地真人发音读单词');
resetSpoken(); clickSay('星期一', 'zh-CN');
ok(spoken.some(s => s.text === '星期一' && s.lang === 'zh-CN'), '中文内容按 zh-CN 朗读');

// 没有本地音频的内容（如句子）自动回退浏览器语音
resetAll(); windowStub.sayEn('This is a whole sentence without local audio.');
ok(spoken.some(s => /whole sentence/.test(s.text) && s.lang === 'en-US'), '无本地音频时回退浏览器语音');

// 发音开关
windowStub.toggleVoice();      // 关闭
resetAll(); visit('#/game/1');
ok(spoken.length === 0 && played.length === 0, '关闭发音后完全静音（TTS 与本地音频都不响）');
windowStub.toggleVoice();      // 重新打开
resetAll(); visit('#/game/1');
ok(spoken.length + played.length >= 1, '重新打开后恢复朗读');

// ---------- 4.4 连点场景：真实最容易「点了没声音」的地方 ----------
const toastEl = documentStub.getElementById('toast');
// 复用同一个 audio 元素时，上一条播完播放头停在末尾；不拉回 0 再 play() 浏览器不会重播，
// 表现就是「同一个词第二次点没声音」。下面两条断言专门盯住它。
resetAll();
windowStub.sayEn('kind');      // 第 1 次
windowStub.sayEn('kind');      // 第 2 次（同一个词，多半是「再听一遍」）
ok(playLog.length === 2, '连点同一个词两次，两次都真的播放了（实为 ' + playLog.length + ' 次）');
ok(playLog.every(p => p.currentTime === 0), '每次播放前都把播放头拉回 0（否则第二次点没声音）');
ok(playLog.every(p => p.pausedBefore), '每次播放前先暂停上一条');
ok(spoken.length === 0, '本地音频可用时不触发浏览器语音');

// 快速换词：前一个 play() 会被浏览器中断并 reject，别把它误判成「播放失败」
// 而用机器语音把上一个词补念一遍 —— 那是连点串音的成因。
resetAll();
windowStub.sayEn('kind');
windowStub.sayEn('swim');
ok(playLog.length === 2 && /kind/.test(playLog[0].src) && /swim/.test(playLog[1].src), '连续换词，各播各的');
ok(spoken.length === 0, '换词时不会把上一个词用机器语音补念一遍（连点串音）');

// 本地音频放不出来（文件缺失/格式不支持）时，要自动回退，不能点了没反应
resetAll(); failNextAudio = true;
windowStub.sayEn('kind');
ok(spoken.some(s => s.text === 'kind'), '本地音频失败时自动回退浏览器语音，不会点了没反应');

// 发音被关掉时点 🔊 要给出提示，而不是静默无反应
windowStub.toggleVoice();      // 关闭
resetAll(); clickSay('swim', 'en-US');
ok(played.length === 0 && spoken.length === 0, '关闭后确实不发声');
ok(toastEl.textContent.indexOf('发音') >= 0, '关闭状态下点 🔊 有明确提示（不会让人以为坏了）');
windowStub.toggleVoice();      // 恢复

// ---------- 4.45 例句发音：整句也要有真人音，不依赖浏览器语音 ----------
const demoSentences = [];
UNITS.forEach(u => (u.lessons || []).forEach(l => {
  if (l.demo && l.demo.type === 'sentence' && l.demo.text) demoSentences.push(l.demo.text);
}));
ok(demoSentences.length >= 6, '教材例句不少于 6 条，实为 ' + demoSentences.length);
let sentLocal = 0;
demoSentences.forEach(function (t) {
  resetAll();
  windowStub.speak(t, 'en-US');
  if (played.length === 1 && /\.mp3$/.test(played[0])) sentLocal++;
});
ok(sentLocal === demoSentences.length,
  '每条例句都有本地真人发音（' + sentLocal + '/' + demoSentences.length + '），不再依赖设备语音库');

// ---------- 4.7 朗读文本清洗：符号不能被念出来 ----------
// 讲解里写的 "fresh / healthy / delicious" 会被念成「斜杠」，破折号会被念成「dash」
const dirty = [];
UNITS.forEach(u => (u.lessons || []).forEach(l => {
  if (l.text) {
    resetAll(); windowStub.speak(l.text, 'zh-CN');
    spoken.forEach(s => { if (/[\/—–]/.test(s.text)) dirty.push('中文讲解: ' + l.text); });
  }
  if (l.demo && l.demo.text) {
    resetAll(); windowStub.speak(l.demo.text, 'en-US');
    spoken.forEach(s => { if (/[\/—–]/.test(s.text)) dirty.push('例句: ' + l.demo.text); });
  }
}));
ok(dirty.length === 0, '讲解与例句朗读时都不含斜杠/破折号（残留 ' + dirty.length + ' 处 ' + dirty.slice(0, 2).join(' | ') + '）');

const foodText = (UNITS[2].lessons || []).map(l => l.text).find(t => t && t.indexOf('fresh') >= 0);
ok(!!foodText, '能定位到食物单元讲解');
resetAll(); windowStub.speak(foodText, 'zh-CN');
ok(spoken.length === 1 && spoken[0].text.indexOf('/') < 0, '食物讲解「fresh / healthy / delicious」不念斜杠');
ok(spoken[0].text.indexOf('，') >= 0 && spoken[0].text.indexOf('fresh') >= 0, '斜杠换成中文逗号停顿，英文词保留');

resetAll(); windowStub.speak('There is / There are', 'en-US');
ok(spoken.some(s => s.text.indexOf(' or ') >= 0 && s.text.indexOf('/') < 0), '英文里的斜杠读成 or，不念 slash');

// ---------- 4.5 语音选择：必须避开音效语音，选中真人语音 ----------
const NOVELTY = ['Bells', 'Bahh', 'Bad News', 'Albert', 'Eddy', 'Grandma'];
resetSpoken(); windowStub.sayEn('Good morning everyone.');   // 句子无本地音频，走浏览器语音
const enVoices = spoken.filter(s => s.lang === 'en-US').map(s => s.voice);
ok(enVoices.length > 0, '英语朗读有实际语音被选中');
ok(enVoices.every(v => v === 'Samantha'), '英语应优先选中真人语音 Samantha，实为 ' + JSON.stringify([...new Set(enVoices)]));
ok(enVoices.every(v => NOVELTY.indexOf(v) < 0), '英语绝不能选中音效/怪腔语音');

resetSpoken(); visit('#/learn/1');   // 讲解页有中文朗读
const zhVoices = spoken.filter(s => s.lang === 'zh-CN').map(s => s.voice);
ok(zhVoices.every(v => v === 'Tingting' || v === null), '中文应优先选中 Tingting 或交给系统默认，实为 ' + JSON.stringify([...new Set(zhVoices)]));
ok(zhVoices.every(v => NOVELTY.indexOf(v) < 0), '中文绝不能选中音效/角色语音（Eddy/Grandma 等）');

// 换声音面板
resetSpoken(); visit('#/voice');
const vpHtml = elCache['app'].innerHTML;
ok(vpHtml.length > 0, '换声音面板可渲染');
ok(vpHtml.includes('Samantha'), '换声音面板列出 Samantha');
ok(vpHtml.includes('Tingting'), '换声音面板列出 Tingting');
ok(!vpHtml.includes('Bells') && !vpHtml.includes('Bahh'), '换声音面板已过滤音效语音 Bells/Bahh');
ok(!vpHtml.includes('Eddy'), '换声音面板已过滤机械角色语音 Eddy');
ok(vpHtml.indexOf('Samantha') < vpHtml.indexOf('Daniel'), '真人语音白名单排在前面（Samantha 先于 Daniel）');
ok(typeof windowStub.resetVoice === 'function', 'resetVoice 已暴露');

// 手动选择按语言隔离：设中文语音不能污染英语，反之亦然
localStorageStub.setItem('pbl_en_g5_voice_uri_zh', 'google-zh-cn');
resetSpoken(); windowStub.sayEn('Good morning everyone.');
ok(spoken.every(s => s.voice === 'Samantha'), '手动设定的中文语音不应影响英语朗读');
resetSpoken(); windowStub.sayZh('你好');
ok(spoken.some(s => s.voice === 'Google 普通话（中国大陆）'), '中文按手动选择生效');
localStorageStub.removeItem('pbl_en_g5_voice_uri_zh');
resetSpoken(); windowStub.sayZh('你好');
ok(spoken.every(s => s.voice === 'Tingting'), '清除手动选择后中文回到 Tingting');

// ---------- 5. 配图渲染边界 ----------
visit('#/learn/3');
const learn3 = elCache['app'].innerHTML;
ok(!learn3.includes('src=""'), '不会出现空图片地址');
const img3 = (learn3.match(/<img /g) || []).length;
ok(img3 === 4, 'Unit3 词汇表应有 4 张配图，实为 ' + img3);
visit('#/game/3');
ok(!elCache['qfig'].innerHTML.includes('<img'), 'Unit3 游戏首题（delicious 抽象词，无配图）不应出现图片占位');
visit('#/quiz/3');
ok(elCache['qfig'].innerHTML.includes('<img'), 'Unit3 测试首题（salad 有配图）应显示图片');

// 单元列表 / 单元页也要能看到图（否则用户进了首页根本见不到配图）
visit('#/units');
const unitsHtml = elCache['app'].innerHTML;
ok((unitsHtml.match(/<img /g) || []).length === 6, '单元列表 6 张缩略图，实为 ' + (unitsHtml.match(/<img /g) || []).length);
visit('#/unit/5');
ok(elCache['app'].innerHTML.includes('unit-hero'), '单元页显示大图');
const appSrc2 = fs.readFileSync(path + 'app.js', 'utf8');
const cssSrc2 = fs.readFileSync(path + 'style.css', 'utf8');
['unit-img', 'unit-hero'].forEach(c => {
  ok(appSrc2.includes(c), 'app.js 使用样式类 ' + c);
  ok(cssSrc2.includes('.' + c), 'style.css 定义样式类 .' + c);
});

console.log('\n==== 测试结果（英语站）====');
console.log('通过 ' + pass + ' / 失败 ' + fail);
process.exit(fail ? 1 : 0);
