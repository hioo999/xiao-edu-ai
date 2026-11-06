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
// 与 test.js 同款：play() 后把播放头推到 1.5 模拟「已播完」，
// 若代码忘了拉回 0，第二次点同一个词就会被下面的断言抓出来。
const played = [];
const playLog = [];
function P() { this._ok = null; this._fail = null; }
P.prototype.then = function (ok, fail) { this._ok = ok; this._fail = fail; return this; };
P.prototype.catch = function (fail) { this._fail = fail; return this; };
P.prototype._reject = function () { if (this._fail) this._fail(); };
let audioElRef = null;
function AudioStub() {
  this._src = ''; this.onerror = null; this.onplaying = null;
  this.currentTime = 0; this._pausedBefore = false; this._pending = null;
  audioElRef = this;
  var self = this;
  Object.defineProperty(this, 'src', {
    get: function () { return self._src; },
    set: function (v) {
      if (self._src && self._src !== v && self._pending) { var p = self._pending; self._pending = null; p._reject(); }
      self._src = v;
    },
  });
}
AudioStub.prototype.pause = function () { this._pausedBefore = true; };
AudioStub.prototype.play = function () {
  played.push(this._src);
  playLog.push({ src: this._src, currentTime: this.currentTime, pausedBefore: this._pausedBefore });
  this._pausedBefore = false;
  this._pending = new P();
  this.currentTime = 1.5;
  return this._pending;
};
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
// ===== 单文件分发版实测（build.js 的产物）=====
const distFile = path + 'dist/五年级英语闯关乐园.html';
if (!fs.existsSync(distFile)) { console.log('还没有 dist 产物，请先运行 node build.js'); process.exit(0); }
const dist = fs.readFileSync(distFile, 'utf8');
const scripts = [...dist.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).join('\n;\n');
const styles = [...dist.matchAll(/<style>([\s\S]*?)<\/style>/g)].map(m => m[1]).join('\n');

ok(dist.length > 500000, 'dist 文件非空');
ok(!/(src|href)="(style\.css|data\.js|store\.js|app\.js|audio\/list\.js)"/.test(dist), 'dist 不再引用外部 css/js');
ok(styles.includes('--orange'), '样式已内联');
ok(/data:image\/(png|jpeg);base64,/.test(dist), '图片已内嵌为 base64');
ok(dist.includes('data:audio/mpeg;base64,'), '发音已内嵌为 base64');

try { vm.runInContext(scripts, sandbox, { filename: 'dist-inline.js' }); ok(true, 'dist 内联脚本可执行，无语法/运行时错误'); }
catch (e) { ok(false, 'dist 脚本执行抛错: ' + e.message); }

const StoreD = windowStub.Store;
ok(Array.isArray(windowStub.UNITS) && windowStub.UNITS.length === 6, 'dist 内 UNITS 完整（6 单元）');
ok(StoreD && typeof StoreD.markStudied === 'function', 'dist 内 Store 可用');

const WId = windowStub.WORD_IMAGES || {};
const wiKeys = Object.keys(WId);
ok(wiKeys.length >= 20, 'WORD_IMAGES 条目数 ' + wiKeys.length);
ok(wiKeys.every(k => /^data:image\/(png|jpeg);base64,/.test(String(WId[k]))), '所有配图已换成 base64（单文件离线可用）');

const AD = windowStub.AUDIO_DATA || {};
const adKeys = Object.keys(AD);
ok(adKeys.length >= 60, 'AUDIO_DATA 条目数 ' + adKeys.length);
ok(adKeys.every(k => /^data:audio\/mpeg;base64,/.test(String(AD[k]))), '所有发音已换成 base64（单文件离线可听）');
ok(Object.keys(windowStub.AUDIO_LIST || {}).length >= 60, 'dist 内发音清单完整');

function visitD(h){ locationStub.hash = h; return elCache['app'] ? elCache['app'].innerHTML : ''; }
ok(visitD('#/').length > 0, 'dist 首页渲染');
ok(visitD('#/').includes('换声音'), 'dist 首页含换声音入口');
ok(visitD('#/map').length > 0, 'dist 地图渲染');
ok(visitD('#/voice').length > 0, 'dist 换声音面板渲染');
StoreD.markStudied(1);
ok(visitD('#/learn/1').length > 0, 'dist 讲解页渲染');
const l1d = elCache['app'].innerHTML;
ok((l1d.match(/<img /g) || []).length >= 4, 'dist 讲解页配图渲染（≥4 张）');
ok(!l1d.includes('src="img/'), 'dist 不残留 img/ 相对路径');
ok(visitD('#/game/1').length > 0, 'dist 游戏渲染');
ok(visitD('#/parent').length > 0, 'dist 家长中心渲染');

// 发音：单词必须走本地音频（dist 里是 base64），不依赖浏览器语音库
resetPlayed(); spoken.length = 0;   // spoken 是桩里的数组，直接清空（resetSpoken 定义在 test.js 后半段）
windowStub.sayEn('kind');
ok(played.length >= 1 && /^data:audio\/mpeg;base64,/.test(played[0]), 'dist 单词发音走内嵌真人音频');
ok(spoken.length === 0, 'dist 有本地音频时不依赖浏览器语音');

// 连点两次同一个词（最典型的「再听一遍」）——每次都得真的从头播
resetPlayed(); spoken.length = 0;
windowStub.sayEn('kind');
windowStub.sayEn('kind');
ok(playLog.length === 2, 'dist 连点同一个词两次都播放（实为 ' + playLog.length + ' 次）');
ok(playLog.every(p => p.currentTime === 0), 'dist 每次播放前播放头归零（否则第二次点没声音）');
ok(spoken.length === 0, 'dist 连点不串音（不会用机器语音补念上一个词）');

// 例句整句也要有内嵌真人发音
const demoD = [];
(windowStub.UNITS || []).forEach(u => (u.lessons || []).forEach(l => {
  if (l.demo && l.demo.type === 'sentence' && l.demo.text) demoD.push(l.demo.text);
}));
let sentOkD = 0;
demoD.forEach(function (t) {
  resetPlayed();
  windowStub.speak(t, 'en-US');
  if (played.length === 1 && /^data:audio\/mpeg;base64,/.test(played[0])) sentOkD++;
});
ok(sentOkD === demoD.length && demoD.length >= 6, 'dist 例句走内嵌真人发音 (' + sentOkD + '/' + demoD.length + ')');

console.log('\n==== 单文件分发版实测 ====');
console.log('通过 ' + pass + ' / 失败 ' + fail);
process.exit(fail ? 1 : 0);
