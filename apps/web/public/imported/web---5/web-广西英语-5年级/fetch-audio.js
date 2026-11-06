// 下载单词真人发音到本地 audio/（不依赖对方设备语音库，别人打开音色也一致）
// 来源：有道 dictvoice 公开接口（仅支持英文单词/短语，中文与长句不支持）
// 用法：node fetch-audio.js
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const https = require('https');

const root = __dirname;
const OUT = path.join(root, 'audio');
if (!fs.existsSync(OUT)) fs.mkdirSync(OUT);

// 读出所有词汇
const sandbox = { window: {} };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(root, 'data.js'), 'utf8'), sandbox);
const UNITS = sandbox.window.UNITS;

const words = [];
UNITS.forEach(u => u.words.forEach(w => { if (w && w.en && words.indexOf(w.en) < 0) words.push(w.en); }));
console.log('待下载词汇：' + words.length + ' 个');

function slug(s) {
  return String(s).toLowerCase().trim().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
}
function get(url) {
  return new Promise((resolve, reject) => {
    const req = https.get(url, { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': '*/*' } }, res => {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) { get(res.headers.location).then(resolve, reject); return; }
      const bufs = [];
      res.on('data', d => bufs.push(d));
      res.on('end', () => resolve(Buffer.concat(bufs)));
    });
    req.on('error', reject);
    req.setTimeout(20000, () => { req.destroy(); reject(new Error('timeout')); });
  });
}

(async function () {
  let ok = 0, bad = [];
  for (let i = 0; i < words.length; i++) {
    const w = words[i];
    const f = slug(w) + '.mp3';
    const dest = path.join(OUT, f);
    if (fs.existsSync(dest) && fs.statSync(dest).size > 2000) { ok++; continue; }
    try {
      const buf = await get('https://dict.youdao.com/dictvoice?audio=' + encodeURIComponent(w) + '&type=2');
      // 接口失败时返回 JSON（很小且非 mp3）
      if (buf.length < 1000 || buf.slice(0, 3).toString() === '{"t') { bad.push(w); continue; }
      fs.writeFileSync(dest, buf);
      ok++;
      process.stdout.write('.');
    } catch (e) { bad.push(w); }
    await new Promise(r => setTimeout(r, 120));   // 别把接口打爆
  }
  console.log('\n下载完成：成功 ' + ok + ' / 失败 ' + bad.length);
  if (bad.length) console.log('失败词（将回退浏览器语音）：' + bad.join(', '));
  const files = fs.readdirSync(OUT).filter(f => /\.mp3$/.test(f));
  const total = files.reduce((a, f) => a + fs.statSync(path.join(OUT, f)).size, 0);
  console.log('本地音频：' + files.length + ' 个，共 ' + (total / 1024).toFixed(0) + ' KB');

  // 生成清单，供 app.js 判断「哪些词有本地发音」
  const list = {};
  files.forEach(f => { list[f.replace(/\.mp3$/, '')] = 1; });
  // 同时声明全局变量与 window 属性：浏览器里两者等价，
  // 但 Node vm 测试环境的 window 只是普通对象，只有 var 声明才会成为全局变量
  fs.writeFileSync(
    path.join(OUT, 'list.js'),
    'var AUDIO_LIST = ' + JSON.stringify(list) + ';\nwindow.AUDIO_LIST = AUDIO_LIST;\n',
    'utf8'
  );
  console.log('已生成清单：audio/list.js（' + Object.keys(list).length + ' 个词）');
})();
