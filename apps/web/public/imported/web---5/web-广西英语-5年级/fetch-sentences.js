// 给教材例句生成「整句」真人发音。
//
// 为什么不用「把例句拆成单词再拼起来」：那样听起来是一个词一个词往外蹦，像机器人点名，
// 学生学不到语调和连读。所以这里直接用系统语音把整句读出来，语调自然、一气呵成。
//
// 为什么不用有道 dictvoice：它对整句很不稳定（"What can you do" 能取到，
// "I can do kung fu" 直接返回 null audio），单词可以，句子靠不住。
//
// 用法：node fetch-sentences.js   （macOS 专用：依赖系统 say 命令 + ffmpeg）
// 换教材改了例句后要重跑一次，否则例句会回退到浏览器语音。
const fs = require('fs');
const path = require('path');
const { execFileSync, spawnSync } = require('child_process');

const root = __dirname;
const audDir = path.join(root, 'audio');
const FFMPEG = fs.existsSync('/opt/homebrew/bin/ffmpeg') ? '/opt/homebrew/bin/ffmpeg' : 'ffmpeg';
const VOICE = 'Samantha';   // macOS 自带的自然女声，读英文句子最像真人
const RATE = 160;           // 略慢一点，小学生听得清

function slug(s) {
  return String(s).toLowerCase().trim().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
}

// 朗读前要清掉会被念出名字的符号：破折号会被读成 "dash"、斜杠读成 "slash"。
// 中文里并列用逗号，英文里用 or，各自听着才自然。
function cleanForSpeech(text, lang) {
  var zh = String(lang || '').indexOf('zh') === 0;
  return String(text)
    .replace(/[—–]/g, zh ? '，' : ', ')        // 破折号 → 停顿
    .replace(/\s*\/\s*/g, zh ? '，' : ' or ')  // 斜杠 → 中文逗号 / 英文 or
    .replace(/([?.!])\s*[,，]\s*/g, '$1 ')     // "? ," 这种别叠一起
    .replace(/[•*#]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

// ---- 读教材例句 ----
const vm = require('vm');
const ctx = { window: {}, console };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(root, 'data.js'), 'utf8'), ctx);
const UNITS = ctx.UNITS || ctx.window.UNITS;

const sentences = [];
const seen = new Set();
UNITS.forEach(function (u) {
  (u.lessons || []).forEach(function (l) {
    if (l.demo && l.demo.type === 'sentence' && l.demo.text && !seen.has(l.demo.text)) {
      seen.add(l.demo.text); sentences.push(l.demo.text);
    }
  });
});

// ---- 清掉上一版「逐词拼接」留下的中间产物 ----
// 拼接方案已被放弃：句子要整句读。虚词（what/you/there/is…）只服务于拼接，不再需要。
const PHRASES = new Set();
UNITS.forEach(function (u) {
  (u.words || []).forEach(function (w) { if (w.en) PHRASES.add(slug(w.en)); });
});
let removed = 0;
fs.readdirSync(audDir).forEach(function (f) {
  if (!/\.mp3$/i.test(f)) return;
  const key = f.replace(/\.mp3$/i, '');
  if (PHRASES.has(key)) return;                              // 教材词汇，保留
  if (sentences.some(s => slug(s) === key)) return;          // 例句本体，稍后覆盖
  try { fs.unlinkSync(path.join(audDir, f)); removed++; } catch (e) {}
});

// ---- 逐句生成 ----
const tmpAiff = path.join(audDir, '_tmp.aiff');
let built = 0, failed = [];
sentences.forEach(function (text) {
  const spoken = cleanForSpeech(text, 'en-US');
  const out = path.join(audDir, slug(text) + '.mp3');
  const r = spawnSync('say', ['-v', VOICE, '-r', String(RATE), '-o', tmpAiff, spoken], { encoding: 'utf8' });
  if (r.status !== 0) { failed.push(text + '（say 失败: ' + (r.stderr || '').trim() + '）'); return; }
  try {
    execFileSync(FFMPEG, ['-y', '-loglevel', 'error', '-i', tmpAiff, '-ac', '1', '-ar', '22050', '-b:a', '48k', out], { stdio: 'ignore' });
    built++;
    console.log('  ♪ ' + slug(text) + '.mp3');
    console.log('      原文：' + text);
    console.log('      朗读：' + spoken);
  } catch (e) {
    failed.push(text + '（转码失败：' + e.message + '）');
  }
});
try { fs.unlinkSync(tmpAiff); } catch (e) {}

// ---- 写清单 ----
const keys = fs.readdirSync(audDir).filter(f => /\.mp3$/i.test(f)).map(f => f.replace(/\.mp3$/i, ''));
const listObj = {};
keys.forEach(k => { listObj[k] = 1; });
fs.writeFileSync(path.join(audDir, 'list.js'),
  'var AUDIO_LIST = ' + JSON.stringify(listObj) + ';\nwindow.AUDIO_LIST = AUDIO_LIST;\n', 'utf8');

console.log('\n清理上一版拼接产物 ' + removed + ' 个');
console.log('例句整句发音 ' + built + ' / ' + sentences.length + ' 条' + (failed.length ? '，失败：\n  ' + failed.join('\n  ') : ''));
console.log('清单共 ' + keys.length + ' 条');
