// 打包成单文件 HTML（方便发给别人：微信/邮件/网盘传一个文件，双击就能跑）
// 用法：node build.js   →  生成 dist/五年级英语闯关乐园.html
// 原理：把 style.css 内联进 <style>，把 data.js/store.js/app.js 内联进 <script>，
//       把 img/*.png 转成 base64 内嵌，再用一小段脚本把 WORD_IMAGES 的路径换成 data URI。
const fs = require('fs');
const path = require('path');

const root = __dirname;
const OUT_DIR = path.join(root, 'dist');
const OUT_NAME = '五年级英语闯关乐园.html';

function read(f) { return fs.readFileSync(path.join(root, f), 'utf8'); }

let html = read('index.html');

// 1) CSS 内联
const css = read('style.css');
html = html.replace(/<link[^>]*href="style\.css[^"]*"[^>]*>/, '<style>\n' + css + '\n</style>');

// 2) 图片转 base64
const imgDir = path.join(root, 'img');
let imgMap = {};
let imgBytes = 0;
if (fs.existsSync(imgDir)) {
  fs.readdirSync(imgDir).forEach(function (f) {
    if (!/\.(png|jpe?g)$/i.test(f)) return;
    const buf = fs.readFileSync(path.join(imgDir, f));
    imgBytes += buf.length;
    const ext = /\.jpe?g$/i.test(f) ? 'jpeg' : 'png';
    imgMap[f.replace(/\.(png|jpe?g)$/i, '')] = 'data:image/' + ext + ';base64,' + buf.toString('base64');
  });
}

// 2.5) 单词真人发音转 base64
const audDir = path.join(root, 'audio');
let audMap = {};
let audBytes = 0;
if (fs.existsSync(audDir)) {
  fs.readdirSync(audDir).forEach(function (f) {
    if (!/\.mp3$/i.test(f)) return;
    const buf = fs.readFileSync(path.join(audDir, f));
    audBytes += buf.length;
    audMap[f.replace(/\.mp3$/i, '')] = 'data:audio/mpeg;base64,' + buf.toString('base64');
  });
}

// 3) JS 内联（清单 → 图片/音频替换 → 数据 → 存储 → 应用，顺序不能乱）
const parts = [];
if (fs.existsSync(path.join(audDir, 'list.js'))) parts.push(read('audio/list.js'));
parts.push(read('data.js'));
if (Object.keys(imgMap).length) {
  parts.push('var IMG_DATA = ' + JSON.stringify(imgMap) + ';\nwindow.IMG_DATA = IMG_DATA;');
  parts.push(
    '(function(){' +
    'if(!window.IMG_DATA||!window.WORD_IMAGES)return;' +
    'for(var k in window.WORD_IMAGES){' +
    'var m=/img\\/(.+?)\\.(?:png|jpe?g)/.exec(window.WORD_IMAGES[k]);' +
    'if(m&&window.IMG_DATA[m[1]])window.WORD_IMAGES[k]=window.IMG_DATA[m[1]];' +
    '}})();'
  );
}
if (Object.keys(audMap).length) {
  parts.push('var AUDIO_DATA = ' + JSON.stringify(audMap) + ';\nwindow.AUDIO_DATA = AUDIO_DATA;');
}
parts.push(read('store.js'));
parts.push(read('app.js'));

const jsAll = parts.join('\n;\n');
html = html.replace(
  /<script src="audio\/list\.js[^"]*"><\/script>\s*<script src="data\.js[^"]*"><\/script>\s*<script src="store\.js[^"]*"><\/script>\s*<script src="app\.js[^"]*"><\/script>/,
  '<script>\n' + jsAll + '\n</script>'
);

// 4) 去掉测试脚本引用（若存在）
html = html.replace(/<script src="test\.js[^"]*"><\/script>/g, '');

// 5) 自检
const checks = [
  ['CSS 已内联', /<style>[\s\S]*--orange/.test(html)],
  ['data.js 已内联', html.includes('window.UNITS') || html.includes('var UNITS')],
  ['app.js 已内联', html.includes('renderVoicePicker')],
  ['图片已内嵌', Object.keys(imgMap).length === 0 || /data:image\/(png|jpeg);base64,/.test(html)],
  ['音频清单已内联', Object.keys(audMap).length === 0 || html.includes('window.AUDIO_LIST')],
  ['发音已内嵌', Object.keys(audMap).length === 0 || html.includes('data:audio/mpeg;base64,')],
  ['无外部 css/js 引用', !/(src|href)="(style\.css|data\.js|store\.js|app\.js|audio\/list\.js)"/.test(html)],
];
let bad = 0;
checks.forEach(function (c) {
  if (!c[1]) { bad++; console.log('  ✗ ' + c[0]); }
});
if (bad) { console.error('打包自检未通过，已中止'); process.exit(1); }

if (!fs.existsSync(OUT_DIR)) fs.mkdirSync(OUT_DIR);
const outPath = path.join(OUT_DIR, OUT_NAME);
fs.writeFileSync(outPath, html, 'utf8');

const size = fs.statSync(outPath).size;
console.log('打包完成：' + outPath);
console.log('图片 ' + Object.keys(imgMap).length + ' 张（原 ' + (imgBytes / 1024).toFixed(0) + ' KB）');
console.log('发音 ' + Object.keys(audMap).length + ' 条（原 ' + (audBytes / 1024).toFixed(0) + ' KB）');
console.log('单文件体积：' + (size / 1024 / 1024).toFixed(2) + ' MB');
console.log('发给别人：把这个文件单独发出去即可，双击就能用。');
