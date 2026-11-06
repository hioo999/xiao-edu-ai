// 重新生成每单元「单词小游戏」的题目，从本单元词汇里抽词 + 同单元干扰项。
// 规则：每单元固定 10 关（3 中英→英 + 3 英→中 + 3 听音选词 + 1 拼写），干扰项取自同单元其它词，答案随机位置。
// 用法：node gen-game.js   （改了 data.js 的 words 后跑一次即可，game 块会被重写）
const fs = require('fs');
const vm = require('vm');

const FILE = 'data.js';
const text = fs.readFileSync(FILE, 'utf8');

// 取出 UNITS（data.js 用 const 声明，不直接挂 window，这里手动导出）
const ctx = { window: {}, console };
vm.createContext(ctx);
vm.runInContext(text + '\n;this.UNITS = UNITS;', ctx);
const UNITS = ctx.UNITS;

function shuffle(a) {
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

// 题目类型轮换：10 关 = 3 中→英 + 3 英→中 + 3 听音 + 1 拼写
const TYPE_CYCLE = ['word', 'w2c', 'listen', 'word', 'w2c', 'listen', 'word', 'w2c', 'listen', 'spell'];

function pickDistractors(words, target, n) {
  const pool = shuffle(words.filter(w => w.en !== target.en));
  return pool.slice(0, n);
}

function makeQuestion(words, target, type) {
  if (type === 'spell') {
    return { type: 'spell', en: target.en, cn: target.cn, q: '根据中文拼写单词' };
  }
  const dist = pickDistractors(words, target, 2);
  let opts, answer;
  if (type === 'word') {
    // 中→英：选项为英文，正确答案=target.en
    opts = [target.en, dist[0].en, dist[1].en];
    answer = 0;
    var q = '“' + target.cn + '”英文是？';
  } else if (type === 'w2c') {
    // 英→中：选项为中文，正确答案=target.cn
    opts = [target.cn, dist[0].cn, dist[1].cn];
    answer = 0;
    var q = target.en + ' 是什么意思？';
  } else { // listen
    // 听音选词：选项为英文，正确答案=target.en
    opts = [target.en, dist[0].en, dist[1].en];
    answer = 0;
    var q = '听发音，选出你听到的单词';
  }
  // 打乱选项并记录正确下标
  const withAns = opts.map((o, i) => ({ o, isRight: i === answer }));
  shuffle(withAns);
  const finalOpts = withAns.map(x => x.o);
  const finalAnswer = withAns.findIndex(x => x.isRight);
  return { type, en: target.en, q, options: finalOpts, answer: finalAnswer };
}

function makeGame(unit) {
  const words = unit.words;
  // 目标词：尽量覆盖更多本单元词（打乱后取前 10 个）
  const targets = shuffle(words.slice()).slice(0, 10);
  const questions = TYPE_CYCLE.map((type, i) => makeQuestion(words, targets[i], type));
  const lines = questions.map(q => {
    if (q.type === 'spell') {
      return "        { type: 'spell', en: '" + q.en + "', cn: '" + q.cn + "', q: '根据中文拼写单词' }";
    }
    const optsStr = '[' + q.options.map(o => "'" + String(o).replace(/'/g, "\\'") + "'").join(', ') + ']';
    return "        { type: '" + q.type + "', en: '" + q.en + "', q: '" + q.q.replace(/'/g, "\\'") + "', options: " + optsStr + ", answer: " + q.answer + " }";
  });
  return "    game: {\n" +
    "      title: '" + unit.game.title + "',\n" +
    "      questions: [\n" +
    lines.join(',\n') + '\n' +
    "      ]\n" +
    "    }";
}

// 用括号匹配替换每个 game 块
function replaceGameBlocks(src, blocks) {
  let i = 0, out = '', bi = 0;
  while (true) {
    const m = src.indexOf('game:', i);
    if (m < 0) { out += src.slice(i); break; }
    const ob = src.indexOf('{', m);
    let depth = 0, j = ob;
    for (; j < src.length; j++) {
      if (src[j] === '{') depth++;
      else if (src[j] === '}') { depth--; if (depth === 0) { j++; break; } }
    }
    out += src.slice(i, m) + blocks[bi++];
    i = j; // j 指向 game 块 '}' 之后（原逗号保留在后续片段）
  }
  return out;
}

const newBlocks = UNITS.map(u => makeGame(u));
const newText = replaceGameBlocks(text, newBlocks);
fs.writeFileSync(FILE, newText, 'utf8');

// 校验：每个 game 恰好 10 题，且答案下标正确（用全新上下文，避免重复声明 UNITS）
const ctx2 = { window: {}, console };
vm.createContext(ctx2);
vm.runInContext(newText + '\n;this.UNITS = UNITS;', ctx2);
const U2 = ctx2.UNITS;
let okCount = 0, errs = [];
U2.forEach(u => {
  const qs = u.game.questions;
  if (qs.length !== 10) errs.push('U' + u.id + ' 题目数=' + qs.length);
  qs.forEach((q, idx) => {
    if (q.type === 'spell') {
      const w = u.words.find(x => x.en === q.en);
      if (!w || w.cn !== q.cn) errs.push('U' + u.id + ' game[' + idx + '] spell cn 不符');
    } else {
      if (!q.options || q.answer < 0 || q.answer >= q.options.length) errs.push('U' + u.id + ' game[' + idx + '] 选项/答案越界');
      else {
        const w = u.words.find(x => x.en === q.en);
        const correct = q.type === 'w2c' ? (w ? w.cn : '') : q.en;
        if (q.options[q.answer] !== correct) errs.push('U' + u.id + ' game[' + idx + '] 答案不对: ' + q.options[q.answer] + ' ≠ ' + correct);
      }
    }
  });
  okCount++;
});
console.log('已重生成 ' + okCount + ' 个单元的单词小游戏（每单元 10 关）。');
console.log(errs.length ? ('⚠️ 校验发现:\n' + errs.join('\n')) : '✅ 校验通过：每单元 10 题，答案下标全部正确');
