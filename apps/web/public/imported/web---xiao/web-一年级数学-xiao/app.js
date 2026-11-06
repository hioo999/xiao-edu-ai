// 一年级数学闯关乐园 · 核心逻辑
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
    toastTimer = setTimeout(function () { toast.classList.remove('show'); }, 1500);
  }

  // ---------- 语音读题（适合识字不多的低龄儿童）----------
  var VOICE_KEY = 'pbl_math_g1_voice';
  var voiceOn = (function () { try { return localStorage.getItem(VOICE_KEY) !== 'off'; } catch (e) { return true; } })();
  var lastQText = '';
  var PICK_KEY = 'pbl_math_g1_voice_uri';
  var tts = (window.speechSynthesis && window.SpeechSynthesisUtterance) ? window.speechSynthesis : null;
  var voices = [];
  function loadVoices() {
    try { if (tts) voices = tts.getVoices() || []; } catch (e) { voices = []; }
    return voices;
  }
  try {
    if (tts) {
      loadVoices();
      if (tts.addEventListener) tts.addEventListener('voiceschanged', loadVoices);   // Chrome 首次为空
    }
  } catch (e) {}

  // 早期写法「取第一个中文语音」，在 macOS 上会撞到 Eddy / Grandma 这类机械角色音，
  // 听起来不像真人。现在：手动选择 > 真人语音白名单 > 过滤音效后取第一个 > 交给系统默认。
  var BAD_VOICE = /(bahh|bells|boing|bubbles|cellos|wobble|zarvox|trinoids|jingle|organ|superstar|whisper|bad news|good news|jester|albert|eddy|flo|reed|rocko|sandy|shelley|grandma|grandpa|compact|novelty)/i;
  var GOOD_ZH = ['tingting', 'ting-ting', 'ting ting', '婷婷', 'google 普通话', 'microsoft xiaoxiao', 'microsoft yaoyao', 'microsoft huihui', 'meijia'];
  function isBad(v) { return BAD_VOICE.test(v.name || '') || BAD_VOICE.test(v.voiceURI || ''); }

  function pickZhVoice() {
    var vs = loadVoices();
    if (!vs.length) return null;
    var uri = '';
    try { uri = localStorage.getItem(PICK_KEY) || ''; } catch (e) {}
    if (uri) { for (var k = 0; k < vs.length; k++) { if (vs[k].voiceURI === uri) return vs[k]; } }
    var i, j;
    for (i = 0; i < GOOD_ZH.length; i++) {
      for (j = 0; j < vs.length; j++) {
        if (/^zh|cmn/i.test((vs[j].lang || '').replace('_', '-')) &&
          (vs[j].name || '').toLowerCase().indexOf(GOOD_ZH[i]) >= 0 && !isBad(vs[j])) return vs[j];
      }
    }
    for (i = 0; i < vs.length; i++) {
      if (/^zh|cmn/i.test((vs[i].lang || '').replace('_', '-')) && !isBad(vs[i])) return vs[i];
    }
    return null;   // 都不行就不指定，用系统默认（通用版）
  }
  function currentVoiceName() {
    if (!tts) return '不支持朗读';
    var v = pickZhVoice();
    return v ? (v.name || '系统默认') : '系统默认';
  }
  // iOS 要求首次发声发生在真实点击里
  var ttsUnlocked = false;
  function unlockTTS() {
    if (ttsUnlocked || !tts) return;
    ttsUnlocked = true;
    try { var u0 = new SpeechSynthesisUtterance(' '); u0.volume = 0; tts.speak(u0); } catch (e) {}
  }
  if (document.addEventListener) {
    document.addEventListener('click', unlockTTS, { once: true });
    document.addEventListener('touchstart', unlockTTS, { once: true });
  }

  function speak(text) {
    try {
      if (!voiceOn || !text) return;
      if (!tts) return;                               // 环境不支持则静默降级
      unlockTTS();
      var u = new SpeechSynthesisUtterance(String(text || ''));
      u.lang = 'zh-CN'; u.rate = 1.0; u.pitch = 1.0;  // 不做变声，越接近原声越清楚
      var v = pickZhVoice(); if (v) u.voice = v;
      // Chrome：cancel() 后立刻 speak() 第一次常被吞掉，只在正在朗读时打断并延后一拍
      try { if (tts.speaking) tts.cancel(); } catch (e) {}
      setTimeout(function () { try { tts.speak(u); } catch (e) {} }, 40);
    } catch (e) { /* 读题失败不影响答题 */ }
  }
  window.speak = speak;
  window.reread = function () { speak(lastQText); };
  window.toggleVoice = function () {
    voiceOn = !voiceOn;
    try { localStorage.setItem(VOICE_KEY, voiceOn ? 'on' : 'off'); } catch (e) {}
    showToast(voiceOn ? '语音已打开' : '语音已关闭');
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

  backBtn.addEventListener('click', function () { history.back(); });

  // ---------- 题目文字 ----------
  function qText(q) {
    if (q.q) return q.q;
    switch (q.type) {
      case 'count': return '数一数，图里有几个？';
      case 'compare': return '比一比，哪边多？';
      case 'shape': return '这是什么图形？';
      case 'calc': return '算一算：' + q.a + ' ' + q.op + ' ' + q.b + ' = ?';
      case 'clock': return '现在是几时？';
      case 'position': return '选一选方向';
      default: return '请作答';
    }
  }

  // ---------- SVG 小图形（用于数数/比多少） ----------
  function glyph(type) {
    switch (type) {
      case 'star': return '<svg width="34" height="34" viewBox="0 0 24 24"><path d="M12 2l2.9 6.3 6.9.7-5.2 4.6 1.5 6.8L12 17.8 5.9 20.4l1.5-6.8L2.2 9l6.9-.7z" fill="#FFC93C"/></svg>';
      case 'apple': return '<svg width="34" height="34" viewBox="0 0 24 24"><circle cx="12" cy="14" r="9" fill="#FF6B6B"/><rect x="11" y="2" width="2" height="6" rx="1" fill="#C9823B"/></svg>';
      case 'heart': return '<svg width="34" height="34" viewBox="0 0 24 24"><path d="M12 21s-7-4.7-9.5-9C1 9 2.5 5 6 5c2 0 3 1 4 2 1-1 2-2 4-2 3.5 0 5 4 3.5 7-2.5 4.3-9.5 9-9.5 9z" fill="#FF6B9D"/></svg>';
      case 'stick': return '<svg width="34" height="34" viewBox="0 0 24 24"><rect x="10" y="3" width="4" height="20" rx="2" fill="#C9823B"/></svg>';
      case 'banana': return '<svg width="34" height="34" viewBox="0 0 24 24"><path d="M3 9c0 7 6 12 13 12 3 0 5-2 5-4 0-2-2-3-4-3-5 0-9-4-9-8 0-2-3 0-5 3z" fill="#FFC93C"/><path d="M8 6c-2-1-4 1-5 3" stroke="#C9823B" stroke-width="1.2" fill="none"/></svg>';
      case 'book': return '<svg width="34" height="34" viewBox="0 0 24 24"><rect x="4" y="5" width="16" height="14" rx="1.5" fill="#C9823B"/><rect x="6" y="7" width="12" height="10" fill="#FFF9F0"/><rect x="11" y="5" width="2" height="14" fill="#B08968"/></svg>';
      case 'pencil': return '<svg width="34" height="34" viewBox="0 0 24 24"><polygon points="4,17 6,19 19,6 17,4" fill="#FFC93C"/><rect x="16" y="2" width="4" height="4" rx="1" fill="#FF6B6B"/><polygon points="4,17 3,21 7,20" fill="#4A3528"/></svg>';
      case 'cat': return '<svg width="34" height="34" viewBox="0 0 24 24"><polygon points="6,10 7,4 11,8" fill="#FF9F43"/><polygon points="18,10 17,4 13,8" fill="#FF9F43"/><circle cx="12" cy="14" r="7" fill="#FF9F43"/><circle cx="9.5" cy="13" r="1.2" fill="#4A3528"/><circle cx="14.5" cy="13" r="1.2" fill="#4A3528"/></svg>';
      case 'dog': return '<svg width="34" height="34" viewBox="0 0 24 24"><ellipse cx="6" cy="14" rx="3" ry="5" fill="#B08968"/><ellipse cx="18" cy="14" rx="3" ry="5" fill="#B08968"/><circle cx="12" cy="14" r="7" fill="#C9823B"/><circle cx="10" cy="13" r="1.2" fill="#4A3528"/><circle cx="14" cy="13" r="1.2" fill="#4A3528"/><circle cx="12" cy="17" r="1.6" fill="#4A3528"/></svg>';
      case 'table': return '<svg width="34" height="34" viewBox="0 0 24 24"><rect x="3" y="8" width="18" height="3" rx="1" fill="#C9823B"/><rect x="5" y="11" width="2" height="9" fill="#B08968"/><rect x="17" y="11" width="2" height="9" fill="#B08968"/></svg>';
      case 'shoe': return '<svg width="34" height="34" viewBox="0 0 24 24"><path d="M3 17c0-1.5 1-2.5 2.5-2.5H11l9 2.5h2c1 0 1 .8 1 1.5V20H4.5C3.7 20 3 18.7 3 17z" fill="#FF6B9D"/><rect x="3" y="12" width="5" height="3" rx="1" fill="#FF6B9D"/></svg>';
      default: return '<svg width="34" height="34" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="#FF9F43"/></svg>';
    }
  }

  // 中文物体名 → 图标（位置题用）
  function nounToKey(n) {
    return { '苹果':'apple', '香蕉':'banana', '书':'book', '铅笔':'pencil', '小猫':'cat', '小狗':'dog',
             '桌子':'table', '鞋子':'shoe', '星星':'star', '心':'heart', '小棒':'stick', '球':'circle' }[n] || 'circle';
  }

  function glyphRow(shape, count) {
    var s = '';
    for (var i = 0; i < count; i++) s += '<span class="fig-item">' + glyph(shape) + '</span>';
    return s;
  }

  // ---------- SVG 立体图形 ----------
  function nameToKey(n) {
    return { '长方体': 'cuboid', '正方体': 'cube', '圆柱': 'cylinder', '球': 'sphere' }[n] || 'cube';
  }

  function shapeSVG(key) {
    switch (key) {
      case 'cuboid': return '<svg class="shape-svg" width="84" height="84" viewBox="0 0 100 100"><polygon points="20,32 62,32 78,46 36,46" fill="#FFC93C"/><polygon points="20,32 36,46 36,78 20,64" fill="#E0A93D"/><polygon points="62,32 78,46 78,78 62,64" fill="#C9823B"/><rect x="36" y="46" width="26" height="32" fill="#FF9F43"/></svg>';
      case 'cube': return '<svg class="shape-svg" width="84" height="84" viewBox="0 0 100 100"><polygon points="34,30 58,30 72,46 48,46" fill="#FFC93C"/><polygon points="34,30 48,46 48,72 34,56" fill="#E0A93D"/><polygon points="58,30 72,46 72,72 58,56" fill="#C9823B"/><rect x="48" y="46" width="24" height="26" fill="#FF9F43"/></svg>';
      case 'cylinder': return '<svg class="shape-svg" width="84" height="84" viewBox="0 0 100 100"><ellipse cx="50" cy="28" rx="28" ry="9" fill="#FFC93C"/><rect x="22" y="28" width="56" height="44" fill="#FF9F43"/><ellipse cx="50" cy="72" rx="28" ry="9" fill="#C9823B"/></svg>';
      case 'sphere': return '<svg class="shape-svg" width="84" height="84" viewBox="0 0 100 100"><circle cx="50" cy="50" r="32" fill="#FF9F43"/><circle cx="40" cy="40" r="8" fill="#FFE9CC"/></svg>';
      default: return '';
    }
  }

  // ---------- 钟面 ----------
  function clockSVG(hour) {
    var cx = 60, cy = 60, r = 46, ticks = '';
    for (var i = 1; i <= 12; i++) {
      var a = (i / 12) * Math.PI * 2 - Math.PI / 2;
      var x = cx + Math.sin(a) * (r - 9), y = cy - Math.cos(a) * (r - 9);
      ticks += '<text class="clock-num" x="' + (x - 5) + '" y="' + (y + 5) + '">' + i + '</text>';
    }
    var ha = (hour / 12) * Math.PI * 2 - Math.PI / 2;
    var hx = cx + Math.sin(ha) * 26, hy = cy - Math.cos(ha) * 26;
    return '<svg class="shape-svg" width="120" height="120" viewBox="0 0 120 120">' +
      '<circle cx="60" cy="60" r="48" fill="#FFF" stroke="#C9823B" stroke-width="4"/>' +
      '<circle cx="60" cy="60" r="4" fill="#4A3528"/>' + ticks +
      '<line x1="60" y1="60" x2="' + hx + '" y2="' + hy + '" stroke="#4A3528" stroke-width="5" stroke-linecap="round"/>' +
      '<line x1="60" y1="60" x2="60" y2="22" stroke="#FF6B6B" stroke-width="3" stroke-linecap="round"/></svg>';
  }

  function positionFig(q) {
    var items = (q && q.items) || ['苹果', '香蕉'];
    var dir = (q && q.dir) || '右';
    function box(n) {
      return '<span class="fig-item">' + glyph(nounToKey(n)) +
        '<div style="font-size:13px;color:#B08968">' + n + '</div></span>';
    }
    var A = box(items[0]), B = box(items[1]);       // B 相对 A 的方位 = dir
    var vert = (dir === '上' || dir === '下' || dir === '前' || dir === '后');
    // 左/上/后：B 在前位（左/上/后）；右/下/前：B 在后位（右/下/前）
    var first = (dir === '左' || dir === '上' || dir === '后') ? B : A;
    var second = (first === B) ? A : B;
    var html = '<div style="display:flex;' + (vert ? 'flex-direction:column;' : 'flex-direction:row;') +
      'gap:22px;align-items:center;justify-content:center">';
    if (dir === '前' || dir === '后') html += '<div style="font-size:13px;color:#B08968">后</div>';
    html += first + second;
    if (dir === '前' || dir === '后') html += '<div style="font-size:13px;color:#B08968">前</div>';
    html += '</div>';
    return html;
  }

  function renderFigure(el, q) {
    if (!el) return;
    if (q.type === 'count') el.innerHTML = glyphRow(q.shape, q.count);
    else if (q.type === 'compare') el.innerHTML =
      '<div style="font-size:28px">' + glyphRow('circle', q.a) + '</div>' +
      '<div style="font-size:20px;font-weight:700;color:#B08968">vs</div>' +
      '<div style="font-size:28px">' + glyphRow('circle', q.b) + '</div>';
    else if (q.type === 'shape') {
      if (q.shapeKey) el.innerHTML = shapeSVG(q.shapeKey);
      else if (q.shapes) el.innerHTML = q.shapes.map(function (n) {
        return '<span class="fig-item">' + shapeSVG(nameToKey(n)) + '<div style="font-size:13px">' + n + '</div></span>';
      }).join('');
    }
    else if (q.type === 'calc') el.innerHTML = '<div style="font-size:38px;font-weight:700;color:#C9823B">' + q.a + ' ' + q.op + ' ' + q.b + ' = ?</div>';
    else if (q.type === 'clock') el.innerHTML = clockSVG(q.hour);
    else if (q.type === 'position') el.innerHTML = positionFig(q);
  }

  // ---------- 单题渲染 + 即时反馈 ----------
  function renderQuestion(q, opts) {
    var correct = q.options[q.answer];
    var html = '<div class="question"><div class="q-text">' + qText(q) + '</div>' +
      '<div class="fig" id="qfig"></div><div class="q-options">';
    q.options.forEach(function (opt, i) {
      html += '<button class="opt-btn" data-i="' + i + '">' + opt + '</button>';
    });
    html += '</div></div>';
    html += '<div class="progress-text">第 ' + opts.cur + ' / ' + opts.total + ' 题</div>';
    html += '<button class="reread-btn" onclick="reread()">🔊 再读一次</button>';
    app.innerHTML = html;
    renderFigure(document.getElementById('qfig'), q);
    lastQText = qText(q);
    speak(lastQText);                       // 自动朗读题目，照顾识字不多的孩子

    var btns = app.querySelectorAll('.opt-btn');
    btns.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var i = +btn.dataset.i;
        btns.forEach(function (b) { b.disabled = true; });
        if (i === q.answer) {
          btn.classList.add('right');
          showToast('答对啦！');
          celebrate(false);                 // 答对撒小彩屑
        } else {
          btn.classList.add('wrong');
          btns[q.answer].classList.add('right');
          showToast('再想想～正确答案是 ' + correct);
          if (opts.isQuiz) Store.addWrong(opts.unitId, qText(q), q.options[i], correct);
        }
        setTimeout(function () { opts.onNext(i === q.answer); }, 950);
      });
    });
  }

  function showResult(title, correct, total, unitId, kind) {
    celebrate(true);                         // 通关撒大彩屑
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

  // ---------- 小游戏 ----------
  function startGame(unitId) {
    var unit = unitById(unitId);
    var qs = unit.game.questions;
    var idx = 0, score = 0;
    function step() {
      if (idx >= qs.length) {
        Store.markStudied(unitId);
        showResult('闯关成功！', score, qs.length, unitId, 'game');
        return;
      }
      renderQuestion(qs[idx], {
        cur: idx + 1, total: qs.length, isQuiz: false, unitId: unitId,
        onNext: function (ok) { if (ok) score++; idx++; step(); }
      });
    }
    step();
  }

  // ---------- 单元测试 ----------
  function startQuiz(unitId) {
    var unit = unitById(unitId);
    var qs = unit.quiz;
    var idx = 0, score = 0;
    function step() {
      if (idx >= qs.length) {
        Store.recordQuiz(unitId, score, qs.length);
        Store.markStudied(unitId);
        showResult('测试完成！', score, qs.length, unitId, 'quiz');
        return;
      }
      renderQuestion(qs[idx], {
        cur: idx + 1, total: qs.length, isQuiz: true, unitId: unitId,
        onNext: function (ok) { if (ok) score++; idx++; step(); }
      });
    }
    step();
  }

  // ---------- 各视图 ----------
  function renderHome() {
    setTop(null);
    var mods = [
      { n: '知识闯关地图', c: 'btn-orange', h: '#/map' },
      { n: '单元学习', c: 'btn-yellow', h: '#/units' },
      { n: '图文讲解', c: 'btn-pink', h: '#/units/explain' },
      { n: '闯关小游戏', c: 'btn-green', h: '#/units/game' },
      { n: '单元测试', c: 'btn-red', h: '#/units/quiz' },
      { n: '我的错题本', c: 'btn-purple', h: '#/wrong' },
      { n: '家长中心', c: 'btn-brown', h: '#/parent' }
    ];
    var html = '<div class="home-head"><h1>一年级数学闯关乐园</h1><p>人教版一年级上册 · 一起玩数学</p></div>' +
      '<div class="voice-bar"><button class="voice-toggle" onclick="toggleVoice()">' + (voiceOn ? '🔊 语音朗读：开' : '🔇 语音朗读：关') + '</button>' +
      '<button class="voice-toggle" onclick="tryVoice()">🎧 试听一下</button>' +
      '<button class="voice-toggle" onclick="go(\'#/voice\')">🗣 换声音</button></div>' +
      '<div class="voice-now">当前声音：' + currentVoiceName() + '</div>' +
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
      html += '<div class="m-name">第' + u.id + '单元 · ' + u.name + '</div>';
      html += '<div class="m-sub">' + u.sub + '</div>';
      if (done) html += '<div class="m-flag">已学习</div>';
      html += '</div>';
      if (i < UNITS.length - 1) html += '<div class="map-line"></div>';
    });
    html += '</div>';
    app.innerHTML = html;
  }

  function renderUnits(mode) {
    var titles = { learn: '单元学习', explain: '图文讲解', game: '闯关小游戏', quiz: '单元测试' };
    var hints = {
      learn: '选一个单元，进去学一学、玩一玩、测一测',
      explain: '选一个单元，看图文讲解',
      game: '选一个单元，玩一玩小游戏',
      quiz: '选一个单元，做单元测试'
    };
    setTop(titles[mode] || '单元学习');
    var html = '<div class="progress-text">' + (hints[mode] || '选一个单元开始') + '</div><div class="unit-list">';
    UNITS.forEach(function (u) {
      // 不同首页模块 → 不同入口动作，避免四个模块都落到同一界面
      var target = '#/unit/' + u.id, cls = 'learn', label = '进去看看';
      if (mode === 'explain') { target = '#/learn/' + u.id; cls = 'explain'; label = '看讲解'; }
      else if (mode === 'game') { target = '#/game/' + u.id; cls = 'game'; label = '玩游戏'; }
      else if (mode === 'quiz') { target = '#/quiz/' + u.id; cls = 'quiz'; label = '做测试'; }

      html += '<div class="unit-card" style="border-left-color:' + u.color + '">' +
        '<div class="u-name">第' + u.id + '单元 · ' + u.name + '</div>' +
        '<div class="u-sub">' + u.sub + '</div><div class="u-actions">';
      if (mode === 'learn') {
        // 单元学习 = 入口 hub：三个按钮分别进讲解/游戏/测试
        html += '<button class="mini-btn learn" onclick="go(\'#/learn/' + u.id + '\')">学一学</button>' +
          '<button class="mini-btn game" onclick="go(\'#/game/' + u.id + '\')">玩一玩</button>' +
          '<button class="mini-btn quiz" onclick="go(\'#/quiz/' + u.id + '\')">测一测</button>';
      } else {
        // 图文讲解/闯关小游戏/单元测试 = 直达对应内容
        html += '<button class="mini-btn ' + cls + '" onclick="go(\'' + target + '\')">' + label + '</button>';
      }
      html += '</div></div>';
    });
    html += '</div>';
    app.innerHTML = html;
  }

  function renderUnit(id) {
    var u = unitById(id);
    if (!u) { go('#/'); return; }
    setTop('第' + id + '单元');
    var html = '<div class="card"><div class="section-title">' + u.name + '</div><div class="progress-text">' + u.sub + '</div></div>';
    html += '<button class="big-btn alt" onclick="go(\'#/learn/' + id + '\')">图文讲解</button>';
    html += '<button class="big-btn alt2" onclick="go(\'#/game/' + id + '\')">玩小游戏</button>';
    html += '<button class="big-btn" onclick="go(\'#/quiz/' + id + '\')">做单元测试</button>';
    html += '<button class="big-btn" style="background:#B08968" onclick="go(\'#/units\')">全部单元</button>';
    app.innerHTML = html;
  }

  function renderLearn(id) {
    var u = unitById(id);
    if (!u) { go('#/'); return; }
    setTop(u.name + ' · 讲解');
    var html = '';
    u.lessons.forEach(function (l) {
      html += '<div class="lesson"><h3>' + l.title + '</h3><div class="fig" id="fig-' + l.title + '"></div><p>' + l.text + '</p></div>';
    });
    html += '<button class="big-btn alt2" onclick="go(\'#/game/' + id + '\')">去玩小游戏</button>';
    html += '<button class="big-btn" onclick="go(\'#/quiz/' + id + '\')">去做测试</button>';
    html += '<button class="big-btn" style="background:#B08968" onclick="go(\'#/unit/' + id + '\')">返回单元</button>';
    app.innerHTML = html;
    u.lessons.forEach(function (l) {
      renderFigure(document.getElementById('fig-' + l.title), l.demo);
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
        var uname = (unitById(w.unitId) || {}).name || ('单元' + w.unitId);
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

  function renderParent() {
    setTop('家长中心');
    var s = Store.stats();
    var html = '<div class="stat-grid">' +
      '<div class="stat-card"><div class="s-num">' + s.studiedCount + '/' + s.totalUnits + '</div><div class="s-label">已学单元</div></div>' +
      '<div class="stat-card"><div class="s-num">' + s.wrongCount + '</div><div class="s-label">累计错题</div></div>' +
      '</div>';
    html += '<div class="weak-box"><h3>薄弱单元</h3>';
    if (s.weak) html += '<div class="progress-text">正确率最低：第' + s.weak.id + '单元 ' + s.weak.name + '（' + s.weak.rate + '%）</div>';
    else html += '<div class="progress-text">还没有测试记录，先做做单元测试吧</div>';
    html += '</div>';
    html += '<div class="weak-box"><h3>各单元正确率</h3>';
    s.list.forEach(function (x) {
      var pct = x.rate;
      var color = pct >= 80 ? 'var(--green)' : (pct >= 60 ? 'var(--gold)' : 'var(--red)');
      html += '<div class="bar-row"><div class="bar-name">第' + x.id + '单元</div>' +
        '<div class="bar-track"><div class="bar-fill" style="width:' + pct + '%;background:' + color + '"></div></div>' +
        '<div class="bar-pct">' + (x.total ? pct + '%' : '-') + '</div></div>';
    });
    html += '</div>';
    html += '<button class="big-btn alt" onclick="clearWrong()">清空错题本</button>';
    html += '<button class="big-btn" style="background:#B08968" onclick="go(\'#/\')">返回首页</button>';
    app.innerHTML = html;
  }

  // ---------- 错题重做：把答错的题自动抽出来再考 ----------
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
      renderQuestion(it.q, {
        cur: idx + 1, total: items.length, isQuiz: true, unitId: it.unitId,
        onNext: function (ok) { if (ok) score++; idx++; step(); }
      });
    })();
  }

  // ---------- 换声音 ----------
  window.tryVoice = function () {
    if (!tts) { showToast('这个浏览器不支持朗读，请换 Chrome / Safari 打开'); return; }
    loadVoices();
    speak('你好，我们一起来学数学吧');
    showToast('正在试听（本机可用语音 ' + voices.length + ' 个）；听不到先确认没静音');
  };
  function renderVoicePicker() {
    setTop('换一个声音');
    loadVoices();
    if (!tts) {
      app.innerHTML = '<div class="card"><p>这个浏览器不支持朗读。<br>请用 Chrome 或 Safari 打开。</p>' +
        '<button class="big-btn" onclick="go(\'#/\')">返回首页</button></div>';
      return;
    }
    if (!voices.length) {
      app.innerHTML = '<div class="card"><p>还没读到可用语音（正在加载）。<br>稍等两秒后重试。</p>' +
        '<button class="big-btn" onclick="go(\'#/voice\')">重新读取</button>' +
        '<button class="big-btn alt" onclick="go(\'#/\')">返回首页</button></div>';
      return;
    }
    var curUri = '';
    try { curUri = localStorage.getItem(PICK_KEY) || ''; } catch (e) {}
    var list = voices.filter(function (v) {
      return /^zh|cmn/i.test((v.lang || '').replace('_', '-')) && !isBad(v);
    }).sort(function (a, b) {
      var ia = GOOD_ZH.findIndex(function (g) { return (a.name || '').toLowerCase().indexOf(g) >= 0; });
      var ib = GOOD_ZH.findIndex(function (g) { return (b.name || '').toLowerCase().indexOf(g) >= 0; });
      return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib);
    });
    var html = '<div class="card"><div class="section-title">选一个最好听的声音</div>' +
      '<div class="progress-text">点「听」试听，点「用这个」选定。已自动屏蔽卡通怪声。</div></div>' +
      '<div class="section-title">中文声音（' + list.length + ' 个）</div><div class="voice-list">';
    list.slice(0, 12).forEach(function (v) {
      var on = (v.voiceURI === curUri) || (!curUri && pickZhVoice() === v);
      html += '<div class="voice-row' + (on ? ' on' : '') + '">' +
        '<div class="v-name">' + (v.name || '') + '<span class="v-lang">' + (v.lang || '') + '</span></div>' +
        '<div class="v-btns">' +
        '<button class="mini-btn learn" data-try="' + (v.voiceURI || '') + '">听</button>' +
        '<button class="mini-btn quiz" data-use="' + (v.voiceURI || '') + '">用这个</button>' +
        '</div></div>';
    });
    html += '</div>';
    if (!list.length) html += '<div class="progress-text">本机没有可用的中文语音</div>';
    html += '<button class="big-btn" style="background:#B08968;margin-top:14px" onclick="resetVoice()">恢复默认声音</button>';
    html += '<button class="big-btn alt" onclick="go(\'#/\')">返回首页</button>';
    app.innerHTML = html;

    app.querySelectorAll('[data-try]').forEach(function (b) {
      b.addEventListener('click', function () {
        var uri = b.getAttribute('data-try');
        try {
          if (!voiceOn) toggleVoice();
          if (tts && tts.speaking) tts.cancel();
          setTimeout(function () {
            var u = new SpeechSynthesisUtterance('你好，我们一起来学数学吧');
            u.lang = 'zh-CN'; u.rate = 1.0; u.pitch = 1.0;
            for (var i = 0; i < voices.length; i++) { if (voices[i].voiceURI === uri) { u.voice = voices[i]; break; } }
            try { tts.speak(u); } catch (e) {}
          }, 40);
        } catch (e) {}
      });
    });
    app.querySelectorAll('[data-use]').forEach(function (b) {
      b.addEventListener('click', function () {
        try { localStorage.setItem(PICK_KEY, b.getAttribute('data-use')); } catch (e) {}
        showToast('已切换声音');
        renderVoicePicker();
      });
    });
  }
  window.resetVoice = function () {
    try { localStorage.removeItem(PICK_KEY); } catch (e) {}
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
