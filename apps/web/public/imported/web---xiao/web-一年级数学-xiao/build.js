// 打包成单文件 HTML（方便发给别人：微信/邮件/网盘传一个文件，双击就能跑）
// 用法：node build.js   →  生成 dist/一年级数学闯关乐园.html
// 原理：把 style.css 内联进 <style>，把 data.js/store.js/app.js 内联进 <script>。
//       本项目没有本地图片（图形都是 SVG 画的），所以打包后体积很小。
const fs = require('fs');
const path = require('path');

const root = __dirname;
const OUT_DIR = path.join(root, 'dist');
const OUT_NAME = '一年级数学闯关乐园.html';

function read(f) { return fs.readFileSync(path.join(root, f), 'utf8'); }

let html = read('index.html');

// 1) CSS 内联
html = html.replace(/<link[^>]*href="style\.css[^"]*"[^>]*>/, '<style>\n' + read('style.css') + '\n</style>');

// 2) JS 内联（顺序不能乱）
const jsAll = [read('data.js'), read('store.js'), read('app.js')].join('\n;\n');
html = html.replace(
  /<script src="data\.js[^"]*"><\/script>\s*<script src="store\.js[^"]*"><\/script>\s*<script src="app\.js[^"]*"><\/script>/,
  '<script>\n' + jsAll + '\n</script>'
);

// 3) 自检
const checks = [
  ['CSS 已内联', /<style>[\s\S]*--orange/.test(html)],
  ['data.js 已内联', /var UNITS|window\.UNITS/.test(html)],
  ['app.js 已内联', html.includes('renderVoicePicker')],
  ['无外部 css/js 引用', !/(src|href)="(style\.css|data\.js|store\.js|app\.js)"/.test(html)],
];
let bad = 0;
checks.forEach(function (c) { if (!c[1]) { bad++; console.log('  ✗ ' + c[0]); } });
if (bad) { console.error('打包自检未通过，已中止'); process.exit(1); }

if (!fs.existsSync(OUT_DIR)) fs.mkdirSync(OUT_DIR);
const outPath = path.join(OUT_DIR, OUT_NAME);
fs.writeFileSync(outPath, html, 'utf8');

console.log('打包完成：' + outPath);
console.log('单文件体积：' + (fs.statSync(outPath).size / 1024).toFixed(0) + ' KB');
console.log('发给别人：把这个文件单独发出去即可，双击就能用。');
