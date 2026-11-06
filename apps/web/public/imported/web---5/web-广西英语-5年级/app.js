// 五年级英语闯关乐园 · 核心逻辑
// 单页应用：哈希路由切换视图；数据来自 data.js(UNITS)，进度/错题来自 store.js(Store)。
(function () {
  'use strict';

  var app = document.getElementById('app');
  var topbar = document.getElementById('topbar');
  var topTitle = document.getElementById('topTitle');
  var backBtn = document.getElementById('backBtn');
  var toast = document.getElementById('toast');
  var toastTimer = null;

  function showToast(m) {
    toast.textContent = m;
    toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toast.classList.remove('show'); }, 1600);
  }

  // ---------- 发音（英语为主，中文提示用 zh）----------
  var VOICE_KEY = 'pbl_en_g5_voice';
  var voiceOn = (function () { try { return localStorage.getItem(VOICE_KEY) !== 'off'; } catch (e) { return true; } })();
  var lastSpeak = { text: '', lang: 'en-US' };

  // 环境自检：部分内置预览窗口/精简浏览器根本没有语音引擎，
  // 那种情况必须明确告诉用户，否则点了没反应只能干瞪眼。
  var tts = (window.speechSynthesis && window.SpeechSynthesisUtterance) ? window.speechSynthesis : null;
  var voices = [];
  function loadVoices() {
    try { if (tts) voices = tts.getVoices() || []; } catch (e) { voices = []; }
    return voices;
  }
  try {
    if (tts) {
      loadVoices();
      // Chrome 首次 getVoices() 返回空数组，要等 voiceschanged 才有值
      if (tts.addEventListener) tts.addEventListener('voiceschanged', loadVoices);
    }
  } catch (e) {}

  // iOS / 部分浏览器要求第一次发声发生在真实的用户点击里，这里先“解锁”一下
  var ttsUnlocked = false;
  function unlockTTS() {
    if (ttsUnlocked || !tts) return;
    ttsUnlocked = true;
    try {
      var u0 = new SpeechSynthesisUtterance(' ');
      u0.volume = 0;
      tts.speak(u0);
    } catch (e) {}
  }
  document.addEventListener('click', unlockTTS, { once: true });
  document.addEventListener('touchstart', unlockTTS, { once: true });

  // 选语音是这次的关键坑：macOS/Chrome 的语音列表里混着一批「音效语音」
  // （Bahh/Bells/Boing/Bubbles/Cellos/Wobble…）和机械感很重的角色语音（Eddy/Flo/Grandma…）。
  // 早期写法是「取第一个语言匹配的」，结果永远先撞上它们 → 听起来不像人、听不清。
  // 现在改成：手动选择 > 真人语音白名单 > 过滤掉音效后取第一个 > 都不行就不指定（交给浏览器默认）。
  var PICK_KEY = 'pbl_en_g5_voice_uri';
  // 音效语音 / 机械怪腔，一律排除
  var BAD_VOICE = /(bahh|bells|boing|bubbles|cellos|wobble|zarvox|trinoids|jingle|organ|superstar|whisper|bad news|good news|jester|albert|eddy|flo|reed|rocko|sandy|shelley|grandma|grandpa|compact|novelty)/i;
  // 真人自然语音，按优先级排序（越靠前越像真人）
  var GOOD_EN = ['samantha', 'karen', 'daniel', 'google us english', 'google uk english female', 'microsoft aria', 'microsoft zira', 'natural', 'alex'];
  var GOOD_ZH = ['tingting', 'ting-ting', 'ting ting', '婷婷', 'google 普通话', 'microsoft xiaoxiao', 'microsoft yaoyao', 'microsoft huihui', 'meijia'];

  function isBad(v) {
    return BAD_VOICE.test(v.name || '') || BAD_VOICE.test(v.voiceURI || '');
  }
  // 供「换声音」面板使用：只列出像人声的语音
  function humanVoices(lang) {
    var vs = loadVoices();
    if (!vs.length) return [];
    var tag = (lang || 'en-US').slice(0, 2).toLowerCase();
    var good = (tag === 'zh') ? GOOD_ZH : GOOD_EN;
    var out = vs.filter(function (v) {
      var l = (v.lang || '').toLowerCase().replace('_', '-');
      return l.indexOf(tag) === 0 && !isBad(v);
    });
    // 白名单里的排前面
    out.sort(function (a, b) {
      var ia = good.findIndex(function (g) { return (a.name || '').toLowerCase().indexOf(g) >= 0; });
      var ib = good.findIndex(function (g) { return (b.name || '').toLowerCase().indexOf(g) >= 0; });
      return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib);
    });
    return out;
  }

  function pickVoice(lang) {
    var vs = loadVoices();
    if (!vs.length) return null;
    var tag = (lang || 'en-US').slice(0, 2).toLowerCase();
    // 1) 用户手动选过就用他选的
    // 按语言分别存：否则选了英语语音后中文也用英语腔念，中文会读不出来
    var uri = '';
    try { uri = localStorage.getItem(PICK_KEY + (tag === 'zh' ? '_zh' : '_en')) || ''; } catch (e) {}
    if (uri) {
      for (var k = 0; k < vs.length; k++) {
        if (vs[k].voiceURI === uri) return vs[k];
      }
    }
    // 2) 真人语音白名单
    var good = (tag === 'zh') ? GOOD_ZH : GOOD_EN;
    var i, j;
    for (i = 0; i < good.length; i++) {
      for (j = 0; j < vs.length; j++) {
        var lj = (vs[j].lang || '').toLowerCase().replace('_', '-');
        if (lj.indexOf(tag) === 0 && (vs[j].name || '').toLowerCase().indexOf(good[i]) >= 0 && !isBad(vs[j])) return vs[j];
      }
    }
    // 3) 过滤掉音效语音后，取第一个同语言的
    for (i = 0; i < vs.length; i++) {
      var li = (vs[i].lang || '').toLowerCase().replace('_', '-');
      if (li.indexOf(tag) === 0 && !isBad(vs[i])) return vs[i];
    }
    // 4) 都不行：不指定 voice，让浏览器用系统默认（通用版）
    return null;
  }

  function currentVoiceName() {
    if (!tts) return '不支持朗读';
    var v = pickVoice('en-US');
    return v ? (v.name || '系统默认') : '系统默认';
  }

  // ---------- 本地真人发音（优先）----------
  // 浏览器自带语音库在不同设备上差别很大（甚至根本没有），单词发音是英语站的核心，
  // 所以单词/短语一律先播本地 mp3（打包时内嵌），播不了才回退浏览器语音。
  function slug(s) {
    return String(s).toLowerCase().trim().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
  }
  function hasAudio(text) {
    var L = typeof AUDIO_LIST !== 'undefined' ? AUDIO_LIST : null;
    return !!(L && L[slug(text)]);
  }
  function audioSrc(text) {
    var s = slug(text);
    var D = (typeof AUDIO_DATA !== 'undefined') ? AUDIO_DATA : null;
    if (D && D[s]) return D[s];
    return 'audio/' + s + '.mp3';
  }
  var audioEl = null;
  var playSeq = 0;      // 播放请求序号：只有「最后一次请求」才允许回退，避免连点串音
  function playLocal(text, onFail) {
    var my = ++playSeq;
    var settled = false;
    function fail() {
      // 连点两个词时，前一个 play() 会被浏览器中断并 reject（AbortError）。
      // 早期写法会把这个中断也当成「播放失败」，于是又用机器语音把上一个词念一遍 →
      // 用户听到「新词的真人音 + 旧词的机器音」混在一起，甚至被 cancel 打断成没声音。
      // 这里用序号判定：只有当前这次请求才有权回退。
      if (settled || my !== playSeq) return;
      settled = true;
      try { onFail(); } catch (e) {}
    }
    function ok() { if (my === playSeq) settled = true; }
    try {
      if (!window.Audio) { fail(); return; }
      if (!audioEl) audioEl = new Audio();
      // 关键：先暂停并把播放头拉回 0。
      // 复用同一个 audio 元素时，上一条播完 currentTime 停在末尾，再 play() 浏览器
      // 不会自动从头播（Safari/部分安卓尤其明显）→ 表现就是「同一个词第二次点没声音」。
      try { audioEl.pause(); } catch (e) {}
      try { audioEl.currentTime = 0; } catch (e) {}
      audioEl.onplaying = ok;
      audioEl.onerror = function () { fail(); };
      audioEl.src = audioSrc(text);
      var p = audioEl.play();
      if (p && p.then) p.then(ok, fail);
      else if (p && p.catch) p.catch(fail);
      // 兜底：个别浏览器/静音态下 play() 既不 resolve 也不 reject，
      // 1.2 秒还没真正起播就判定失败，交给浏览器语音，避免点了永远没反应。
      setTimeout(function () { if (my === playSeq && !settled) fail(); }, 1200);
    } catch (e) { fail(); }
  }

  // speak(text, lang)  lang: 'en-US' 读单词/句子，'zh-CN' 读中文提示
  function speak(text, lang) {
    try {
      if (!text) return;
      // 发音被关掉时，点了没声最容易让人以为「坏了」——明确说一句，别静默
      if (!voiceOn) { showToast('发音现在是关的，点右上角「🔇 发音：关」可以打开'); return; }
      // 英文单词/短语优先播本地真人音频（打包后是内嵌音频，任何设备音色一致）
      if (hasAudio(text) && (lang === 'en-US' || lang === 'en')) {
        playLocal(text, function () {
          if (tts) { ttsSpeak(text, lang); return; }
          showToast('本地发音放不出来，且这个浏览器不支持朗读，建议换 Chrome / Safari 打开');
        });
        return;
      }
      // 句子等没有本地音频的内容：走浏览器语音；设备没有语音引擎时明确提示
      if (!tts) { showToast('这个浏览器没有语音引擎，读不了句子；单词发音不受影响'); return; }
      ttsSpeak(text, lang);
    } catch (e) { /* 发音失败不影响答题 */ }
  }

  // 朗读前先洗一遍文本：斜杠会被念成 "slash"、破折号念成 "dash"，
  // 讲解里写的 "fresh / healthy / delicious" 学生听着就成了「斜杠」，必须换成自然停顿。
  // 中文并列用中文逗号，英文用 or，各自听着才顺。
  function cleanForSpeech(text, lang) {
    var zh = String(lang || '').indexOf('zh') === 0;
    return String(text)
      .replace(/[—–]/g, zh ? '，' : ', ')        // 破折号 → 停顿
      .replace(/\s*\/\s*/g, zh ? '，' : ' or ')  // 斜杠 → 中文逗号 / 英文 or
      .replace(/([?.!])\s*[,，]\s*/g, '$1 ')     // 别叠成 "? ,"
      .replace(/[•*#]/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function ttsSpeak(text, lang) {
    try {
      if (!voiceOn || !text) return;
      if (!tts) return;                               // 环境不支持则静默降级
      var t = cleanForSpeech(text, lang);
      if (!t) return;
      unlockTTS();
      var u = new SpeechSynthesisUtterance(t);
      u.lang = lang || 'en-US';
      u.rate = (lang === 'zh-CN') ? 1.0 : 0.9;        // 英语略慢便于听清，但别太慢（失真反而不清楚）
      var v = pickVoice(u.lang); if (v) u.voice = v;  // v 为 null 时不指定，交给浏览器默认（通用版）
      // Chrome 已知问题：cancel() 之后紧接着 speak()，第一次常常被静默吞掉。
      // 所以只在确实正在朗读时才打断，并延后一拍再播。
      try { if (tts.speaking) tts.cancel(); } catch (e) {}
      setTimeout(function () { try { tts.speak(u); } catch (e) {} }, 40);
    } catch (e) { /* 发音失败不影响答题 */ }
  }
  window.speak = speak;

  // 试听 + 自检：用户不确定有没有声音时点这个，会明确告诉他设备情况
  window.tryVoice = function () {
    loadVoices();
    var n = 0;
    try { n = Object.keys((typeof AUDIO_LIST !== 'undefined') ? AUDIO_LIST : {}).length; } catch (e) {}
    // 用词汇表里真实存在的词试听，确保走本地真人发音
    var w = (UNITS && UNITS[0] && UNITS[0].words && UNITS[0].words[0]) ? UNITS[0].words[0].en : 'hello';
    speak(w, 'en-US');
    if (n) {
      showToast('正在试听「' + w + '」：本地真人发音 ' + n + ' 个已就绪（听不到请确认没静音）');
    } else if (tts) {
      showToast('正在试听（浏览器语音 ' + voices.length + ' 个）；听不到请确认没静音');
    } else {
      showToast('这个浏览器不支持朗读，也没有本地发音文件，请换 Chrome / Safari 打开');
    }
  };
  // 单词卡/题目里的发音按钮：参数是单词，固定用英语
  window.sayEn = function (w) { lastSpeak = { text: w, lang: 'en-US' }; speak(w, 'en-US'); };
  // 读中文内容（题干、讲解）
  window.sayZh = function (t) { lastSpeak = { text: t, lang: 'zh-CN' }; speak(t, 'zh-CN'); };
  window.replay = function () { speak(lastSpeak.text, lastSpeak.lang); };

  // 所有 🔊 按钮统一走 data-say / data-lang，避免把文字塞进 onclick 里转义出错
  document.addEventListener('click', function (e) {
    var b = e.target && e.target.closest ? e.target.closest('[data-say]') : null;
    if (!b) return;
    var t = b.getAttribute('data-say') || '';
    var lang = b.getAttribute('data-lang') || 'en-US';
    if (!t) return;
    lastSpeak = { text: t, lang: lang };
    speak(t, lang);
  });

  // ---------- 词汇配图 ----------
  function imgByEn(en) {
    if (!en || typeof WORD_IMAGES === 'undefined') return '';
    return WORD_IMAGES[en] || '';
  }
  function esc(s) {
    return String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
  }
  // 单元缩略图：取本单元第一个有配图的单词，让单元列表一眼能看到图
  function unitThumb(u) {
    if (!u || !u.words) return '';
    for (var i = 0; i < u.words.length; i++) {
      var s = imgByEn(u.words[i].en);
      if (s) return s;
    }
    return '';
  }
  // 跨全部单元查词（讲解页的示例词没有单元上下文，用它兜底）
  function findWord(en) {
    for (var i = 0; i < UNITS.length; i++) {
      var w = wordByEn(UNITS[i], en);
      if (w) return w;
    }
    return null;
  }
  function imgBox(src, cls) {
    if (!src) return '';
    return '<div class="' + (cls || 'fig-img') + '"><img src="' + src + '" alt="" loading="lazy"></div>';
  }
  window.toggleVoice = function () {
    voiceOn = !voiceOn;
    try { localStorage.setItem(VOICE_KEY, voiceOn ? 'on' : 'off'); } catch (e) {}
    showToast(voiceOn ? '发音已打开' : '发音已关闭');
    renderHome();
  };

  // ---------- 庆祝动画 ----------
  function celebrate(big) {
    try {
      if (!document.body) return;
      var n = big ? 26 : 10;
      var colors = ['#FF9F43', '#FFC93C', '#FF6B9D', '#5FC97A', '#FF6B6B', '#B07CD6'];
      for (var i = 0; i < n; i++) {
        var d = document.createElement('div');
        d.className = 'confetti';
        d.style.left = (Math.random() * 100) + 'vw';
        d.style.background = colors[i % colors.length];
        d.style.animationDelay = (Math.random() * 0.3) + 's';
        d.style.setProperty('--dx', (Math.random() * 120 - 60) + 'px');
        document.body.appendChild(d);
        (function (el) { setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 1300); })(d);
      }
    } catch (e) {}
  }

  function go(hash) { location.hash = hash; }

  function setTop(title) {
    if (title) { topTitle.textContent = title; topbar.classList.add('show'); }
    else { topbar.classList.remove('show'); }
  }

  function unitById(id) {
    for (var i = 0; i < UNITS.length; i++) { if (UNITS[i].id == id) return UNITS[i]; }
    return null;
  }
  // 在某单元词汇表里查单词（拼写题/讲解要用音标和中文）
  function wordByEn(u, en) {
    if (!u || !u.words) return null;
    for (var i = 0; i < u.words.length; i++) { if (u.words[i].en === en) return u.words[i]; }
    return null;
  }

  backBtn.addEventListener('click', function () { history.back(); });

  // ---------- 题目文字 ----------
  function qText(q) { return q.q || '请作答'; }

  // ---------- 单词卡（讲解/词汇表用）----------
  function wordRowHTML(w) {
    return '<div class="word-row"><div class="word-main">' +
      '<div class="word-en">' + w.en + '</div>' +
      (w.ph ? '<div class="word-ph">' + w.ph + '</div>' : '') +
      '<div class="word-cn">' + w.cn + '</div>' +
      (w.ex ? '<div class="word-ex">' + w.ex + '</div>' : '') +
      '</div>' +
      imgBox(imgByEn(w.en), 'word-img') +
      '<button class="spk-btn" data-say="' + w.en.replace(/"/g, '&quot;') + '" data-lang="en-US">🔊</button></div>';
  }

  // ---------- 题目配图/卡片 ----------
  function renderFigure(el, q) {
    if (!el) return;
    var h = '';
    if (q.type === 'word') {
      // 中→英：给中文意思 + 配图，不露英文
      var w = wordByEn(unitById(q._uid), q.en) || findWord(q.en);
      h = imgBox(imgByEn(q.en), 'fig-img') +
        '<div class="big-cn">' + (w ? w.cn : '') + '</div>';
      if (w && w.ph) h += '<div class="big-ph">' + w.ph + '</div>';
    } else if (q.type === 'w2c') {
      // 英→中：显示英文单词 + 配图 + 发音按钮（图帮助理解词义）
      h = imgBox(imgByEn(q.en), 'fig-img') +
        '<div class="big-word">' + q.en + '</div>' +
        '<button class="spk-btn" data-say="' + q.en.replace(/"/g, '&quot;') + '" data-lang="en-US">🔊</button>';
    } else if (q.type === 'listen') {
      // 听力：不给图也不显示单词，只给大喇叭（给图就等于送答案了）
      h = '<button class="play-big" data-say="' + q.en.replace(/"/g, '&quot;') + '" data-lang="en-US">🔊</button>' +
        '<div class="listen-hint">点喇叭听发音（可多听几遍）</div>';
    } else if (q.type === 'spell') {
      h = imgBox(imgByEn(q.en), 'fig-img') +
        '<div class="big-cn">' + q.cn + '</div><div class="listen-hint">看着图，把单词拼出来</div>';
    } else if (q.type === 'sentence') {
      h = '<div class="sentence-box">' + q.text + '</div>';
    }
    el.innerHTML = h;
  }

  // ---------- 单题渲染 + 即时反馈 ----------
  function renderQuestion(q, opts) {
    var correct = q.options ? q.options[q.answer] : q.en;
    var html = '<div class="question"><div class="q-text">' + qText(q) + '</div>' +
      '<div class="fig" id="qfig"></div>';

    if (q.type === 'spell') {
      html += '<div class="spell-box">' +
        '<input class="spell-input" id="spellIn" type="text" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="输入英文单词" />' +
        '<button class="spell-go" id="spellGo">提交</button></div>' +
        '<div class="spell-tip">提示：' + q.en.charAt(0) + ' … 共 ' + q.en.replace(/ /g, '').length + ' 个字母</div>';
    } else {
      html += '<div class="q-options">';
      q.options.forEach(function (opt, i) {
        html += '<button class="opt-btn" data-i="' + i + '">' + opt + '</button>';
      });
      html += '</div>';
    }
    html += '</div>';
    html += '<div class="q-bar"><button class="q-speak" onclick="replay()">🔊 再读一次</button></div>';
    html += '<div class="progress-text">第 ' + opts.cur + ' / ' + opts.total + ' 题</div>';
    app.innerHTML = html;
    renderFigure(document.getElementById('qfig'), q);

    // 自动朗读：英→中 / 听力题读英文单词；其余读中文题干。
    // 注意：拼写题（中→英）只读题干、绝不读单词，否则等于直接报答案。
    if (q.type === 'w2c' || q.type === 'listen') lastSpeak = { text: q.en || '', lang: 'en-US' };
    else if (q.type === 'sentence') lastSpeak = { text: q.text || q.q || '', lang: 'en-US' };
    else lastSpeak = { text: qText(q), lang: 'zh-CN' };
    speak(lastSpeak.text, lastSpeak.lang);

    function finish(isRight, yourAns) {
      if (isRight) { showToast('答对啦！'); celebrate(false); }
      else { showToast('正确答案是：' + correct); }
      if (!isRight && opts.isQuiz) Store.addWrong(opts.unitId, qText(q), yourAns, correct);
      setTimeout(function () { opts.onNext(isRight); }, 1000);
    }

    if (q.type === 'spell') {
      var input = document.getElementById('spellIn');
      var btn = document.getElementById('spellGo');
      function submit() {
        var val = (input.value || '').trim().toLowerCase();
        if (!val) { showToast('先写出单词哦'); return; }
        btn.disabled = true; input.disabled = true;
        var right = (val === String(q.en).toLowerCase());
        input.style.borderColor = right ? 'var(--green)' : 'var(--red)';
        if (right) { speak(q.en, 'en-US'); }   // 拼对了读一遍，加深印象
        if (!right) {
          var tip = document.createElement('div');
          tip.className = 'spell-tip';
          tip.innerHTML = '正确拼写：<b>' + q.en + '</b>';
          input.parentNode.parentNode.appendChild(tip);
        }
        finish(right, input.value);
      }
      btn.addEventListener('click', submit);
      input.addEventListener('keydown', function (e) { if (e.key === 'Enter') submit(); });
      return;
    }

    var btns = app.querySelectorAll('.opt-btn');
    btns.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var i = +btn.dataset.i;
        btns.forEach(function (b) { b.disabled = true; });
        if (i === q.answer) {
          btn.classList.add('right');
          // 选完顺带读一遍单词，加深印象
          if (q.type === 'word' || q.type === 'w2c' || q.type === 'listen') speak(q.en, 'en-US');
        } else {
          btn.classList.add('wrong');
          btns[q.answer].classList.add('right');
        }
        finish(i === q.answer, q.options[i]);
      });
    });
  }

  function showResult(title, correct, total, unitId, kind) {
    celebrate(true);
    var starCount = total ? Math.round((correct / total) * 3) : 0;
    var stars = '★★★'.slice(0, starCount) + '☆☆☆'.slice(0, 3 - starCount);
    var html = '<div class="card"><div class="section-title">' + title + '</div>' +
      '<div class="result-score">' + correct + ' / ' + total + '</div>' +
      '<div class="stars">' + stars + '</div></div>';
    html += '<button class="big-btn" onclick="go(\'#/unit/' + unitId + '\')">回到单元</button>';
    if (kind === 'quiz') html += '<button class="big-btn alt" onclick="go(\'#/units/quiz\')">再做一套测试</button>';
    else html += '<button class="big-btn alt" onclick="go(\'#/units/game\')">再玩一次</button>';
    html += '<button class="big-btn alt2" onclick="go(\'#/\')">返回首页</button>';
    app.innerHTML = html;
  }

  // ---------- 小游戏 / 测试（共用跑题引擎）----------
  function runSet(unitId, list, kind, doneTitle) {
    var idx = 0, score = 0;
    (function step() {
      if (idx >= list.length) {
        if (kind === 'quiz') Store.recordQuiz(unitId, score, list.length);
        Store.markStudied(unitId);
        showResult(doneTitle, score, list.length, unitId, kind);
        return;
      }
      var q = list[idx];
      q._uid = unitId;                       // 供 renderFigure 查词汇表
      renderQuestion(q, {
        cur: idx + 1, total: list.length, isQuiz: (kind === 'quiz'), unitId: unitId,
        onNext: function (ok) { if (ok) score++; idx++; step(); }
      });
    })();
  }
  function startGame(unitId) {
    var u = unitById(unitId); if (!u) { go('#/'); return; }
    runSet(unitId, u.game.questions, 'game', '闯关成功！');
  }
  function startQuiz(unitId) {
    var u = unitById(unitId); if (!u) { go('#/'); return; }
    runSet(unitId, u.quiz, 'quiz', '测试完成！');
  }

  // ---------- 各视图 ----------
  function renderHome() {
    setTop(null);
    var mods = [
      { n: '知识闯关地图', c: 'btn-orange', h: '#/map' },
      { n: '单元学习', c: 'btn-yellow', h: '#/units' },
      { n: '图文讲解', c: 'btn-pink', h: '#/units/explain' },
      { n: '单词小游戏', c: 'btn-green', h: '#/units/game' },
      { n: '单元测试', c: 'btn-red', h: '#/units/quiz' },
      { n: '我的错题本', c: 'btn-purple', h: '#/wrong' },
      { n: '家长中心', c: 'btn-brown', h: '#/parent' }
    ];
    var html = '<div class="home-head"><h1>五年级英语闯关乐园</h1><p>人教版 PEP 五年级上册 · 一起学英语</p></div>' +
      '<div class="voice-bar">' +
      '<button class="voice-toggle" onclick="toggleVoice()">' + (voiceOn ? '🔊 发音：开' : '🔇 发音：关') + '</button>' +
      '<button class="voice-toggle" onclick="tryVoice()">🎧 试听一下</button>' +
      '<button class="voice-toggle" onclick="go(\'#/voice\')">🗣 换声音</button></div>' +
      '<div class="voice-now">当前声音：' + esc(currentVoiceName()) + '</div>' +
      '<div class="module-grid">';
    mods.forEach(function (m) {
      html += '<button class="module-btn ' + m.c + '" onclick="go(\'' + m.h + '\')">' + m.n + '</button>';
    });
    html += '</div>';
    app.innerHTML = html;
  }

  function renderMap() {
    setTop('知识闯关地图');
    var prog = Store.getProgress();
    var html = '<div class="map">';
    UNITS.forEach(function (u, i) {
      var done = prog[u.id] && prog[u.id].studied;
      html += '<div class="map-node' + (done ? ' done' : '') + '" onclick="go(\'#/unit/' + u.id + '\')">';
      html += '<div class="m-name">Unit ' + u.id + ' · ' + u.cn + '</div>';
      html += '<div class="m-sub">' + u.name + '</div>';
      if (done) html += '<div class="m-flag">已学习</div>';
      html += '</div>';
      if (i < UNITS.length - 1) html += '<div class="map-line"></div>';
    });
    html += '</div>';
    app.innerHTML = html;
  }

  // 单元列表按“入口模式”区分，避免四个模块都落到同一界面
  function renderUnits(mode) {
    var titles = { learn: '单元学习', explain: '图文讲解', game: '单词小游戏', quiz: '单元测试' };
    var hints = {
      learn: '选一个单元，进去学单词、玩游戏、做测试',
      explain: '选一个单元，看词汇与句型讲解',
      game: '选一个单元，玩单词小游戏',
      quiz: '选一个单元，做单元测试'
    };
    setTop(titles[mode] || '单元学习');
    var html = '<div class="progress-text">' + (hints[mode] || '选一个单元开始') + '</div><div class="unit-list">';
    UNITS.forEach(function (u) {
      var target = '#/unit/' + u.id, cls = 'learn', label = '进去看看';
      if (mode === 'explain') { target = '#/learn/' + u.id; cls = 'explain'; label = '看讲解'; }
      else if (mode === 'game') { target = '#/game/' + u.id; cls = 'game'; label = '玩游戏'; }
      else if (mode === 'quiz') { target = '#/quiz/' + u.id; cls = 'quiz'; label = '做测试'; }

      html += '<div class="unit-card" style="border-left-color:' + u.color + '">' +
        imgBox(unitThumb(u), 'unit-img') +
        '<div class="u-main">' +
        '<div class="u-name">Unit ' + u.id + ' · ' + u.cn + '</div>' +
        '<div class="u-sub">' + u.name + '</div><div class="u-actions">';
      if (mode === 'learn') {
        html += '<button class="mini-btn learn" onclick="go(\'#/learn/' + u.id + '\')">学单词</button>' +
          '<button class="mini-btn game" onclick="go(\'#/game/' + u.id + '\')">玩一玩</button>' +
          '<button class="mini-btn quiz" onclick="go(\'#/quiz/' + u.id + '\')">测一测</button>';
      } else {
        html += '<button class="mini-btn ' + cls + '" onclick="go(\'' + target + '\')">' + label + '</button>';
      }
      html += '</div></div></div>';
    });
    html += '</div>';
    app.innerHTML = html;
  }

  function renderUnit(id) {
    var u = unitById(id);
    if (!u) { go('#/'); return; }
    setTop('Unit ' + id);
    var html = '<div class="card"><div class="section-title">' + u.cn + '</div>' +
      imgBox(unitThumb(u), 'unit-hero') +
      '<div class="progress-text">' + u.name + '</div></div>';
    html += '<button class="big-btn alt" onclick="go(\'#/learn/' + id + '\')">词汇与讲解</button>';
    html += '<button class="big-btn alt2" onclick="go(\'#/game/' + id + '\')">玩小游戏</button>';
    html += '<button class="big-btn" onclick="go(\'#/quiz/' + id + '\')">做单元测试</button>';
    html += '<button class="big-btn" style="background:#B08968" onclick="go(\'#/units\')">全部单元</button>';
    app.innerHTML = html;
  }

  function renderLearn(id) {
    var u = unitById(id);
    if (!u) { go('#/'); return; }
    setTop(u.cn + ' · 讲解');
    var html = '';
    u.lessons.forEach(function (l, i) {
      html += '<div class="lesson"><h3>' + l.title +
        '<button class="spk-btn tiny" data-say="' + esc(l.text) + '" data-lang="zh-CN" title="朗读讲解">🔊</button></h3>' +
        '<div class="fig" id="fig-' + i + '" style="background:var(--bg);border-radius:14px;padding:12px;margin:8px 0;min-height:60px;display:flex;flex-direction:column;align-items:center;justify-content:center"></div>' +
        '<p>' + l.text + '</p>';
      // 句型示例额外给一个“读这句话”按钮
      if (l.demo && l.demo.type === 'sentence' && l.demo.text) {
        html += '<button class="read-sentence" data-say="' + esc(l.demo.text) + '" data-lang="en-US">🔊 读这句英文</button>';
      }
      html += '</div>';
    });
    html += '<div class="card"><div class="section-title">本单元词汇（点 🔊 听发音）</div><div class="word-list">';
    u.words.forEach(function (w) { html += wordRowHTML(w); });
    html += '</div></div>';
    html += '<button class="big-btn alt2" onclick="go(\'#/game/' + id + '\')">去玩小游戏</button>';
    html += '<button class="big-btn" onclick="go(\'#/quiz/' + id + '\')">去做测试</button>';
    html += '<button class="big-btn" style="background:#B08968" onclick="go(\'#/unit/' + id + '\')">返回单元</button>';
    app.innerHTML = html;
    u.lessons.forEach(function (l, i) {
      renderFigure(document.getElementById('fig-' + i), l.demo || {});
    });
  }

  function renderWrong() {
    setTop('我的错题本');
    var ws = Store.getWrongs();
    var html = '';
    if (!ws.length) {
      html += '<div class="empty-tip">还没有错题，真棒！</div>';
    } else {
      ws.slice().reverse().forEach(function (w) {
        var uname = (unitById(w.unitId) || {}).cn || ('Unit ' + w.unitId);
        html += '<div class="wrong-item"><div class="w-q">' + uname + '：' + w.q + '</div>' +
          '<div class="w-a">你的答案：<span class="wrong">' + w.yourAns + '</span>　正确答案：<span class="right">' + w.correctAns + '</span></div></div>';
      });
      html += '<button class="big-btn alt" onclick="go(\'#/wrong/practice\')">练一练错题</button>';
      html += '<button class="big-btn alt2" onclick="clearWrong()">清空错题本</button>';
    }
    html += '<button class="big-btn" style="background:#B08968" onclick="go(\'#/\')">返回首页</button>';
    app.innerHTML = html;
  }

  function clearWrong() {
    Store.clearWrongs();
    showToast('错题本已清空');
    renderWrong();
  }

  // ---------- 错题重做 ----------
  function startWrongPractice() {
    var ws = Store.getWrongs();
    if (!ws.length) { showToast('还没有错题可以练'); renderWrong(); return; }
    var items = [];
    ws.forEach(function (w) {
      var u = unitById(w.unitId); if (!u) return;
      var pool = (u.quiz || []).concat((u.game && u.game.questions) || []);
      for (var i = 0; i < pool.length; i++) { if (qText(pool[i]) === w.q) { items.push({ q: pool[i], unitId: w.unitId }); break; } }
    });
    if (!items.length) { showToast('题目已更新，暂时无法重练'); renderWrong(); return; }
    var idx = 0, score = 0;
    (function step() {
      if (idx >= items.length) {
        Store.markStudied(items[0].unitId);
        showResult('错题练完啦！', score, items.length, items[0].unitId, 'quiz');
        return;
      }
      var it = items[idx];
      it.q._uid = it.unitId;
      renderQuestion(it.q, {
        cur: idx + 1, total: items.length, isQuiz: true, unitId: it.unitId,
        onNext: function (ok) { if (ok) score++; idx++; step(); }
      });
    })();
  }

  function renderParent() {
    setTop('家长中心');
    var s = Store.stats();
    var html = '<div class="stat-grid">' +
      '<div class="stat-card"><div class="s-num">' + s.studiedCount + '/' + s.totalUnits + '</div><div class="s-label">已学单元</div></div>' +
      '<div class="stat-card"><div class="s-num">' + s.wrongCount + '</div><div class="s-label">累计错题</div></div>' +
      '</div>';
    html += '<div class="weak-box"><h3>薄弱单元</h3>';
    if (s.weak) html += '<div class="progress-text">正确率最低：Unit ' + s.weak.id + ' ' + s.weak.name + '（' + s.weak.rate + '%）</div>';
    else html += '<div class="progress-text">还没有测试记录，先做做单元测试吧</div>';
    html += '</div>';
    html += '<div class="weak-box"><h3>各单元正确率</h3>';
    s.list.forEach(function (x) {
      var pct = x.rate;
      var color = pct >= 80 ? 'var(--green)' : (pct >= 60 ? 'var(--gold)' : 'var(--red)');
      html += '<div class="bar-row"><div class="bar-name">Unit ' + x.id + '</div>' +
        '<div class="bar-track"><div class="bar-fill" style="width:' + pct + '%;background:' + color + '"></div></div>' +
        '<div class="bar-pct">' + (x.total ? pct + '%' : '-') + '</div></div>';
    });
    html += '</div>';
    html += '<button class="big-btn alt" onclick="clearWrong()">清空错题本</button>';
    html += '<button class="big-btn" style="background:#B08968" onclick="go(\'#/\')">返回首页</button>';
    app.innerHTML = html;
  }

  // ---------- 换声音：列出本机「像人声」的语音，可试听、可切换 ----------
  function renderVoicePicker() {
    setTop('换一个声音');
    loadVoices();
    if (!tts) {
      app.innerHTML = '<div class="card"><p>这个浏览器不支持朗读功能。<br>请用 Chrome 或 Safari 打开本页面。</p>' +
        '<button class="big-btn" onclick="go(\'#/\')">返回首页</button></div>';
      return;
    }
    if (!voices.length) {
      app.innerHTML = '<div class="card"><p>还没读到可用语音（浏览器正在加载）。<br>请稍等两秒后点下面的按钮重试。</p>' +
        '<button class="big-btn" onclick="go(\'#/voice\')">重新读取</button>' +
        '<button class="big-btn alt" onclick="go(\'#/\')">返回首页</button></div>';
      return;
    }
    var html = '<div class="card"><div class="section-title">选一个听起来最舒服的声音</div>' +
      '<div class="progress-text">点「听」试听，点「用这个」选定。英语和中文各选一个。已自动屏蔽音效类声音。</div></div>';

    function group(title, lang, sample) {
      var list = humanVoices(lang);
      var tag = (lang || 'en-US').slice(0, 2).toLowerCase();
      var curUri = '';
      try { curUri = localStorage.getItem(PICK_KEY + (tag === 'zh' ? '_zh' : '_en')) || ''; } catch (e) {}
      var s = '<div class="section-title" style="margin-top:14px">' + title + '（' + list.length + ' 个）</div>';
      if (!list.length) return s + '<div class="progress-text">本机没有可用的该类语音</div>';
      s += '<div class="voice-list">';
      list.slice(0, 12).forEach(function (v) {
        var on = (v.voiceURI === curUri) || (!curUri && pickVoice(lang) === v);
        s += '<div class="voice-row' + (on ? ' on' : '') + '">' +
          '<div class="v-name">' + esc(v.name) + '<span class="v-lang">' + esc(v.lang) + '</span></div>' +
          '<div class="v-btns">' +
          '<button class="mini-btn learn" data-try="' + esc(v.voiceURI) + '" data-trylang="' + lang + '">听</button>' +
          '<button class="mini-btn quiz" data-use="' + esc(v.voiceURI) + '" data-uselang="' + lang + '">用这个</button>' +
          '</div></div>';
      });
      s += '</div><button class="big-btn alt" data-try="' + esc(sample.uri || '') + '" data-trylang="' + lang + '" data-trytext="' + esc(sample.text) + '">试听一句</button>';
      return s;
    }
    html += group('英语声音', 'en-US', { text: 'Hello! Nice to meet you.' });
    html += group('中文声音', 'zh-CN', { text: '你好，我们一起学英语吧' });
    html += '<button class="big-btn" style="background:#B08968;margin-top:14px" onclick="resetVoice()">恢复默认声音</button>';
    html += '<button class="big-btn alt" onclick="go(\'#/\')">返回首页</button>';
    app.innerHTML = html;

    app.querySelectorAll('[data-try]').forEach(function (b) {
      b.addEventListener('click', function () {
        var uri = b.getAttribute('data-try');
        var lang = b.getAttribute('data-trylang') || 'en-US';
        var txt = b.getAttribute('data-trytext') || ((lang === 'zh-CN') ? '你好，我们一起学英语吧' : 'Hello! Nice to meet you.');
        try {
          if (!voiceOn) { toggleVoice(); }
          if (tts && tts.speaking) tts.cancel();
          setTimeout(function () {
            var u = new SpeechSynthesisUtterance(txt);
            u.lang = lang === 'zh-CN' ? 'zh-CN' : 'en-US';
            u.rate = lang === 'zh-CN' ? 1.0 : 0.9;
            if (uri) {
              for (var i = 0; i < voices.length; i++) { if (voices[i].voiceURI === uri) { u.voice = voices[i]; break; } }
            } else {
              var v = pickVoice(u.lang); if (v) u.voice = v;
            }
            try { tts.speak(u); } catch (e) {}
          }, 40);
        } catch (e) {}
      });
    });
    app.querySelectorAll('[data-use]').forEach(function (b) {
      b.addEventListener('click', function () {
        var lg = b.getAttribute('data-uselang') || 'en-US';
        var tag = lg.slice(0, 2).toLowerCase();
        try { localStorage.setItem(PICK_KEY + (tag === 'zh' ? '_zh' : '_en'), b.getAttribute('data-use')); } catch (e) {}
        showToast('已切换声音');
        renderVoicePicker();
      });
    });
  }
  window.resetVoice = function () {
    try { localStorage.removeItem(PICK_KEY + '_en'); localStorage.removeItem(PICK_KEY + '_zh'); } catch (e) {}
    showToast('已恢复默认声音');
    renderVoicePicker();
  };

  // ---------- 路由 ----------
  function router() {
    var raw = location.hash.slice(1);
    var parts = raw.split('/').filter(Boolean);
    var head = parts[0];
    window.scrollTo(0, 0);
    if (!head) { renderHome(); return; }
    if (head === 'map') return renderMap();
    if (head === 'units') return renderUnits(parts[1] || 'learn');
    if (head === 'unit') return renderUnit(parts[1]);
    if (head === 'learn') return renderLearn(parts[1]);
    if (head === 'game') return startGame(parts[1]);
    if (head === 'quiz') return startQuiz(parts[1]);
    if (head === 'wrong') return (parts[1] === 'practice') ? startWrongPractice() : renderWrong();
    if (head === 'parent') return renderParent();
    if (head === 'voice') return renderVoicePicker();
    renderHome();
  }

  window.go = go;
  window.clearWrong = clearWrong;
  window.addEventListener('hashchange', router);
  router();
})();
