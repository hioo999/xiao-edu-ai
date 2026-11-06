// ui.js —— 视觉与音效工具：撒花、音效、遮罩、加载徽标、人脸光圈

const confettiCanvas = document.getElementById('confetti');
const mask = document.getElementById('mask');
const maskText = document.getElementById('mask-text');
const overlay = document.getElementById('overlay');

const badge = document.getElementById('badge');
const badgeText = document.getElementById('badge-text');
const badgeBack = document.getElementById('badge-back');
const badgeSpin = document.getElementById('badge-spin');

let badgeBackHandler = null;
export function onBadgeBack(fn) {
  badgeBackHandler = fn;
}
if (badgeBack) {
  badgeBack.addEventListener('click', () => {
    if (badgeBackHandler) badgeBackHandler();
  });
}

/* ---------------- 音效（WebAudio 合成，无需音频文件） ---------------- */
let audioCtx = null;
function ctx() {
  if (!audioCtx) {
    const AC = window.AudioContext || window.webkitAudioContext;
    audioCtx = new AC();
  }
  if (audioCtx.state === 'suspended') audioCtx.resume();
  return audioCtx;
}
function tone(freq, start, dur, gain = 0.18) {
  const ac = ctx();
  const o = ac.createOscillator();
  const g = ac.createGain();
  o.type = 'triangle';
  o.frequency.value = freq;
  g.gain.setValueAtTime(0.0001, ac.currentTime + start);
  g.gain.exponentialRampToValueAtTime(gain, ac.currentTime + start + 0.02);
  g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + start + dur);
  o.connect(g).connect(ac.destination);
  o.start(ac.currentTime + start);
  o.stop(ac.currentTime + start + dur + 0.02);
}
export function playSuccess() {
  try { tone(523, 0, 0.18); tone(659, 0.1, 0.18); tone(784, 0.2, 0.3); } catch (e) {}
}
export function playPop() {
  try { tone(440, 0, 0.08, 0.12); } catch (e) {}
}
// 输：下行两音（短促、不刺耳，避免打击感）
export function playLose() {
  try { tone(392, 0, 0.14); tone(294, 0.14, 0.26); } catch (e) {}
}
// 平：同音两下（表示“重来”）
export function playTie() {
  try { tone(494, 0, 0.1); tone(494, 0.16, 0.12); } catch (e) {}
}
// 夺胜号角：上行四音（整场获胜的仪式感，比单局成功的三音更厚）
export function playFanfare() {
  try {
    tone(523, 0, 0.16); tone(659, 0.12, 0.16);
    tone(784, 0.24, 0.18); tone(1047, 0.38, 0.5, 0.22);
  } catch (e) {}
}

// 开场号令：游戏化“开始”音效，多种风格可切换（用于猜拳开局的“战意”铺垫）
// 默认变体可由 window.__HERALD_VARIANT__ 注入（'A'|'B'|'C'|'D'），调试试听页用它切换。
export function playHerald(variant) {
  const v = variant || window.__HERALD_VARIANT__ || 'B';
  if (window.__BOOTH_TEST__) {
    window.__heraldPlayed = (window.__heraldPlayed || 0) + 1;
    window.__heraldVariant = v;
  }
  try {
    if (v === 'B') return heraldB();
    if (v === 'C') return heraldC();
    if (v === 'D') return heraldD();
    return heraldA();
  } catch (e) {}
}
// 变体 A：史诗战鼓号角（原版加强）——三记渐强战鼓 + 加厚上行号角
function heraldA() {
  kick(0, 0.7); kick(0.18, 0.82); kick(0.40, 1.0, 0.34);
  brass(262, 0.42, 0.24, 0.18);
  brass(330, 0.60, 0.24, 0.17);
  brass(392, 0.78, 0.24, 0.18);
  brass(523, 0.98, 0.42, 0.22);
  // 号角叠加高八度方波，提亮“金属感”
  square(523, 0.98, 0.42, 0.06);
}
// 变体 B：能量蓄力启动（经典 RPG “Ready”——蓄力扫频 + 重击 + 明亮上行琶音）
function heraldB() {
  sweep(0, 0.46, 180, 1300);           // 蓄力 whoosh
  kick(0.46, 1.0, 0.30);               // 蓄满重击
  arp(0.52, [523, 659, 784, 1047], 0.066, 0.16, 'square'); // 明亮琶音 C5-E5-G5-C6
}
// 变体 C：街机三连鼓 + 大和弦（格斗游戏 “Fight!” 前奏——短促有冲击力）
function heraldC() {
  kick(0, 0.7); kick(0.11, 0.85); kick(0.22, 1.0, 0.30);
  hat(0.11, 0.10); hat(0.22, 0.12);
  chord(0.33, [523, 659, 784, 1047], 0.20, 0.20, 'square'); // 明亮大三和弦 + 高八度
}
// 变体 D：电影渐强号角（塞尔达式开场 CG——低音垫 + 渐强铜管 + 顶点重鼓，庄严）
function heraldD() {
  pad(0, 1.5, 131, 0.16);              // 低音弦垫 C3
  brass(262, 0.0, 0.30, 0.13);
  brass(330, 0.30, 0.30, 0.16);
  brass(392, 0.60, 0.30, 0.19);
  kick(0.90, 1.0, 0.34);               // 顶点重鼓
  brass(523, 0.90, 0.56, 0.24);        // 顶点长号
  square(523, 0.90, 0.56, 0.05);
}

// 战鼓：低频快速下滑 + 短促包络（heavy 加大衰减与音量，更“砸”）
function kick(start, gain = 0.6, decay = 0.24) {
  const ac = ctx();
  const o = ac.createOscillator();
  const g = ac.createGain();
  o.type = 'sine';
  o.frequency.setValueAtTime(160, ac.currentTime + start);
  o.frequency.exponentialRampToValueAtTime(42, ac.currentTime + start + 0.12);
  g.gain.setValueAtTime(gain, ac.currentTime + start);
  g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + start + decay);
  o.connect(g).connect(ac.destination);
  o.start(ac.currentTime + start);
  o.stop(ac.currentTime + start + decay + 0.02);
}
// 铜管：锯齿波经低通，更厚更“铜”
function brass(freq, start, dur, gain = 0.15) {
  const ac = ctx();
  const o = ac.createOscillator();
  const g = ac.createGain();
  const f = ac.createBiquadFilter();
  o.type = 'sawtooth';
  o.frequency.value = freq;
  f.type = 'lowpass';
  f.frequency.value = 1900;
  g.gain.setValueAtTime(0.0001, ac.currentTime + start);
  g.gain.exponentialRampToValueAtTime(gain, ac.currentTime + start + 0.05);
  g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + start + dur);
  o.connect(f).connect(g).connect(ac.destination);
  o.start(ac.currentTime + start);
  o.stop(ac.currentTime + start + dur + 0.02);
}
// 方波（提亮、增加“电子/铜”金属泛音）
function square(freq, start, dur, gain = 0.12) {
  const ac = ctx();
  const o = ac.createOscillator();
  const g = ac.createGain();
  const f = ac.createBiquadFilter();
  o.type = 'square';
  o.frequency.value = freq;
  f.type = 'lowpass';
  f.frequency.value = 2600;
  g.gain.setValueAtTime(0.0001, ac.currentTime + start);
  g.gain.exponentialRampToValueAtTime(gain, ac.currentTime + start + 0.04);
  g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + start + dur);
  o.connect(f).connect(g).connect(ac.destination);
  o.start(ac.currentTime + start);
  o.stop(ac.currentTime + start + dur + 0.02);
}
// 军鼓/镲（噪声短促，增加鼓点层次）
function hat(start, gain = 0.1) {
  const ac = ctx();
  const dur = 0.05;
  const buf = ac.createBuffer(1, ac.sampleRate * dur, ac.sampleRate);
  const d = buf.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / d.length);
  const src = ac.createBufferSource();
  src.buffer = buf;
  const f = ac.createBiquadFilter();
  f.type = 'highpass';
  f.frequency.value = 7000;
  const g = ac.createGain();
  g.gain.setValueAtTime(gain, ac.currentTime + start);
  g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + start + dur);
  src.connect(f).connect(g).connect(ac.destination);
  src.start(ac.currentTime + start);
  src.stop(ac.currentTime + start + dur + 0.01);
}
// 和弦（多音同时，短促明亮）
function chord(start, freqs, dur, gain = 0.16, type = 'square') {
  freqs.forEach((fr, i) => {
    const ac = ctx();
    const o = ac.createOscillator();
    const g = ac.createGain();
    const f = ac.createBiquadFilter();
    o.type = type;
    o.frequency.value = fr;
    f.type = 'lowpass';
    f.frequency.value = 2800;
    const gg = gain / Math.sqrt(freqs.length);
    g.gain.setValueAtTime(0.0001, ac.currentTime + start);
    g.gain.exponentialRampToValueAtTime(gg, ac.currentTime + start + 0.03);
    g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + start + dur);
    o.connect(f).connect(g).connect(ac.destination);
    o.start(ac.currentTime + start);
    o.stop(ac.currentTime + start + dur + 0.02);
  });
}
// 上升扫频（能量蓄力感）
function sweep(start, dur, from, to, gain = 0.14) {
  const ac = ctx();
  const o = ac.createOscillator();
  const g = ac.createGain();
  o.type = 'triangle';
  o.frequency.setValueAtTime(from, ac.currentTime + start);
  o.frequency.exponentialRampToValueAtTime(to, ac.currentTime + start + dur);
  // 轻微颤音
  const lfo = ac.createOscillator();
  const lfoG = ac.createGain();
  lfo.frequency.value = 18;
  lfoG.gain.value = 8;
  lfo.connect(lfoG).connect(o.frequency);
  g.gain.setValueAtTime(0.0001, ac.currentTime + start);
  g.gain.exponentialRampToValueAtTime(gain, ac.currentTime + start + 0.04);
  g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + start + dur);
  o.connect(g).connect(ac.destination);
  o.start(ac.currentTime + start);
  o.stop(ac.currentTime + start + dur + 0.02);
  lfo.start(ac.currentTime + start);
  lfo.stop(ac.currentTime + start + dur + 0.02);
}
// 琶音（逐音上行，明亮）
function arp(start, freqs, step, dur, type = 'square', gain = 0.16) {
  freqs.forEach((fr, i) => {
    const ac = ctx();
    const o = ac.createOscillator();
    const g = ac.createGain();
    const f = ac.createBiquadFilter();
    o.type = type;
    o.frequency.value = fr;
    f.type = 'lowpass';
    f.frequency.value = 3200;
    const t = start + i * step;
    g.gain.setValueAtTime(0.0001, ac.currentTime + t);
    g.gain.exponentialRampToValueAtTime(gain, ac.currentTime + t + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + t + dur);
    o.connect(f).connect(g).connect(ac.destination);
    o.start(ac.currentTime + t);
    o.stop(ac.currentTime + t + dur + 0.02);
  });
}
// 长音垫（低音持续，营造庄严底噪）
function pad(start, dur, freq, gain = 0.14) {
  const ac = ctx();
  const o = ac.createOscillator();
  const g = ac.createGain();
  o.type = 'sawtooth';
  o.frequency.value = freq;
  const f = ac.createBiquadFilter();
  f.type = 'lowpass';
  f.frequency.value = 600;
  g.gain.setValueAtTime(0.0001, ac.currentTime + start);
  g.gain.exponentialRampToValueAtTime(gain, ac.currentTime + start + 0.3);
  g.gain.setValueAtTime(gain, ac.currentTime + start + dur - 0.3);
  g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + start + dur);
  o.connect(f).connect(g).connect(ac.destination);
  o.start(ac.currentTime + start);
  o.stop(ac.currentTime + start + dur + 0.02);
}

/* ---------------- 语音播报（Web Speech API，纯前端、离线可用） ---------------- */
let rpsVoices = [];
function loadVoices() {
  if (!('speechSynthesis' in window)) return;
  rpsVoices = window.speechSynthesis.getVoices() || [];
}
if ('speechSynthesis' in window) {
  loadVoices();
  window.speechSynthesis.onvoiceschanged = loadVoices;
}
// 朗读文本（默认中文）。返回是否成功触发朗读；不可用时静默返回 false，由屏幕文案兜底。
export function speak(text, opts = {}) {
  const { lang = 'zh-CN', rate = 1.05, pitch = 1 } = opts;
  try {
    const synth = window.speechSynthesis;
    if (!synth) return false;
    synth.cancel(); // 打断上一条，避免排队堆积（连续开局时尤其重要）
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang;
    u.rate = rate;
    u.pitch = pitch;
    const zh = rpsVoices.find((v) => /zh|cmn|Chinese|中文/i.test(v.lang || '') || /zh|cmn/i.test(v.name || ''));
    if (zh) u.voice = zh;
    synth.speak(u);
    if (window.__BOOTH_TEST__) (window.__speakLog = window.__speakLog || []).push(text);
    return true;
  } catch (e) {
    return false;
  }
}

/* ---------------- 预生成女声（MiniMax，比浏览器念稿自然） ---------------- */
const VOICE_FILES = {
  first: 'audio/first.mp3',       // 第一局：石头剪刀布，Ready Go！
  next: 'audio/next.mp3',         // 后续开局：预备
  win: 'audio/win.mp3',           // 玩家胜：耶，你赢了！
  lose: 'audio/lose.mp3',         // 电脑胜：电脑赢了
  tie: 'audio/tie.mp3',           // 平局：平局，再来一次
  nogesture: 'audio/nogesture.mp3', // 没识别到手势
  again: 'audio/again.mp3',       // 一轮结束：还要再来一局吗
  matchpoint: 'audio/matchpoint.mp3', // 赛点
  camfail: 'audio/camfail.mp3',   // 摄像头没打开
  loading: 'audio/loading.mp3',   // 正在准备摄像头
  endwin: 'audio/endwin.mp3',     // 一轮结束·你赢
  endlose: 'audio/endlose.mp3',   // 一轮结束·电脑赢
};
let voiceEl = null;
export function playVoice(key) {
  const src = VOICE_FILES[key];
  if (!src) return false;
  try {
    if (voiceEl) { try { voiceEl.pause(); voiceEl.currentTime = 0; } catch (e) {} }
    voiceEl = new Audio(src);
    const p = voiceEl.play();
    if (p && p.catch) p.catch(() => {});
    if (window.__BOOTH_TEST__) (window.__voiceLog = window.__voiceLog || []).push(key);
    return true;
  } catch (e) {
    return false;
  }
}
export function stopVoice() {
  if (voiceEl) { try { voiceEl.pause(); voiceEl.currentTime = 0; } catch (e) {} }
}

/* 倒计时数字：独立音频池，不打断主语音，与 3-2-1 逐拍精确对齐 */
const COUNT_SRC = { 3: 'audio/count3.mp3', 2: 'audio/count2.mp3', 1: 'audio/count1.mp3' };
const countEls = {};
export function preloadCount() {
  [3, 2, 1].forEach((n) => {
    if (countEls[n]) return;
    try {
      const a = new Audio(COUNT_SRC[n]);
      a.preload = 'auto';
      a.load();
      countEls[n] = a;
    } catch (e) {}
  });
}
export function playCount(n) {
  if (window.__BOOTH_TEST__) (window.__countLog = window.__countLog || []).push(n);
  const a = countEls[n];
  if (!a) { preloadCount(); return; }
  try {
    a.currentTime = 0;
    const p = a.play();
    if (p && p.catch) p.catch(() => {});
  } catch (e) {}
}

/* ---------------- 撒花 ---------------- */
export function confettiBurst() {
  const c = confettiCanvas;
  c.width = c.clientWidth;
  c.height = c.clientHeight;
  const cx = c.width / 2;
  const cy = c.height * 0.42;
  const colors = ['#F59E0B', '#FF6B6B', '#22C55E', '#8B5CF6', '#FBBF24', '#34D399'];
  const parts = [];
  for (let i = 0; i < 140; i++) {
    const a = Math.random() * Math.PI * 2;
    const sp = 4 + Math.random() * 9;
    parts.push({
      x: cx, y: cy,
      vx: Math.cos(a) * sp,
      vy: Math.sin(a) * sp - 4,
      r: 4 + Math.random() * 6,
      color: colors[(Math.random() * colors.length) | 0],
      rot: Math.random() * Math.PI,
      vr: (Math.random() - 0.5) * 0.3,
      life: 1,
    });
  }
  const start = performance.now();
  function frame(now) {
    const t = now - start;
    const ctx2 = c.getContext('2d');
    ctx2.clearRect(0, 0, c.width, c.height);
    let alive = false;
    for (const p of parts) {
      p.vy += 0.22;
      p.x += p.vx; p.y += p.vy; p.rot += p.vr;
      p.life -= 0.012;
      if (p.life > 0 && p.y < c.height + 30) {
        alive = true;
        ctx2.save();
        ctx2.translate(p.x, p.y);
        ctx2.rotate(p.rot);
        ctx2.globalAlpha = Math.max(0, p.life);
        ctx2.fillStyle = p.color;
        ctx2.fillRect(-p.r / 2, -p.r / 2, p.r, p.r * 0.6);
        ctx2.restore();
      }
    }
    if (alive && t < 1600) requestAnimationFrame(frame);
    else ctx2.clearRect(0, 0, c.width, c.height);
  }
  requestAnimationFrame(frame);
}

/* ---------------- 全屏遮罩（首次启动摄像头等） ---------------- */
export function showMask(text) {
  maskText.textContent = text || '加载中…';
  mask.classList.remove('hidden');
}
export function hideMask() {
  mask.classList.add('hidden');
}

/* ---------------- 加载徽标（非阻塞，镜子/画面照常显示） ---------------- */
export function showBadge(text) {
  badgeText.textContent = text || '加载中…';
  badge.classList.remove('hidden');
  badge.classList.remove('badge-error');
  badgeSpin.classList.remove('hidden');
  badgeBack.classList.add('hidden');
}
export function showBadgeError(text) {
  badgeText.textContent = text || '加载失败';
  badge.classList.remove('hidden');
  badge.classList.add('badge-error');
  badgeSpin.classList.add('hidden');
  badgeBack.classList.remove('hidden');
}
export function hideBadge() {
  badge.classList.add('hidden');
}

/* ---------------- 人脸光圈（在 overlay 上绘制，多人不同颜色） ---------------- */
const FACE_COLORS = ['#22C55E', '#F59E0B', '#8B5CF6', '#06B6D4', '#EC4899'];
export function drawFaceRings(detections) {
  const ctx2 = overlay.getContext('2d');
  const w = (overlay.width = overlay.clientWidth);
  const h = (overlay.height = overlay.clientHeight);
  ctx2.clearRect(0, 0, w, h);
  detections.forEach((det, i) => {
    const b = det.boundingBox || det.box || det;
    if (!b) return;
    const x = (1 - (b.originX + b.width)) * w; // 视频已镜像，x 左右翻转对齐
    const y = b.originY * h;
    const bw = b.width * w;
    const bh = b.height * h;
    const color = FACE_COLORS[i % FACE_COLORS.length];
    ctx2.strokeStyle = color;
    ctx2.lineWidth = 6;
    ctx2.shadowColor = color;
    ctx2.shadowBlur = 18;
    ctx2.beginPath();
    ctx2.ellipse(x + bw / 2, y + bh / 2, bw / 2 + 8, bh / 2 + 8, 0, 0, Math.PI * 2);
    ctx2.stroke();
    ctx2.shadowBlur = 0;
  });
}
export function clearOverlay() {
  const ctx2 = overlay.getContext('2d');
  overlay.width = overlay.clientWidth;
  overlay.height = overlay.clientHeight;
  ctx2.clearRect(0, 0, overlay.width, overlay.height);
}
