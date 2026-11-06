// app.js —— 主编排：页面状态机 + 三种模式循环
import { startCamera, stopCamera, captureFrame, video } from './camera.js';
import { initGesture, detect as detectGesture, labelOf } from './gesture.js';
import { initObject, classifyVideo, classifyImage, MIN_CONF } from './object.js';
import { initFace, detect as detectFace } from './face.js';
import {
  confettiBurst, playSuccess, playPop, playLose, playTie, playFanfare, playHerald, speak, playVoice, stopVoice, preloadCount, playCount, showMask, hideMask,
  showBadge, showBadgeError, hideBadge, clearOverlay, drawFaceRings, onBadgeBack,
} from './ui.js?v=20261029j';
import { withTimeout } from './mediapipe.js';

// 开场号令变体可通过 URL ?herald=A|B|C|D 临时覆盖（方便现场对比，不改代码）
try {
  const hp = new URLSearchParams(location.search).get('herald');
  if (hp && /^[ABCD]$/.test(hp)) window.__HERALD_VARIANT__ = hp;
} catch (e) {}

/* ---------------- DOM ---------------- */
const screens = {
  attract: document.getElementById('screen-attract'),
  menu: document.getElementById('screen-menu'),
  gesture: document.getElementById('screen-gesture'),
  object: document.getElementById('screen-object'),
  face: document.getElementById('screen-face'),
};
const topbar = document.getElementById('topbar');
const camWrap = document.getElementById('cam-wrap');
const btnBack = document.getElementById('btn-back');
const liveLabel = document.getElementById('live-label');
const gestureResult = document.getElementById('gesture-result');
const rpsPanel = document.getElementById('rps-panel');
const rpsYou = document.getElementById('rps-you');
const rpsCpu = document.getElementById('rps-cpu');
const rpsOutcome = document.getElementById('rps-outcome');
const btnRpsAgain = document.getElementById('btn-rps-again');
const btnRpsSpeed = document.getElementById('btn-rps-speed');
const objectResult = document.getElementById('object-result');
const objectFrame = document.getElementById('object-frame');
const objectHint = document.getElementById('object-hint');
const btnShoot = document.getElementById('btn-shoot');
const faceCounter = document.getElementById('face-counter');
const faceFrame = document.getElementById('face-frame');
const faceGuide = document.getElementById('face-guide');
const faceCard = document.getElementById('face-card');
const fcTitle = document.getElementById('fc-title');
const fcMeta = document.getElementById('fc-meta');

/* ---------------- 状态 ---------------- */
let current = 'attract';
let rafId = null;
let idleTimer = null;
let isLoading = false;
let loadToken = 0;
let gestureReady = false;  // 手势模式真正就绪（模型加载完、enterGesture 已跑）才允许开局
const IDLE_MS = 30000;

/* ---------------- RPS 节奏档位 ----------------
   reveal：3-2-1 倒计时总时长；hold：结果的最短展示（看完就弹「下一把」，不再干等） */
const RPS_SPEEDS = {
  fast:   { reveal: 900,  hold: 700,  label: '⚡ 快' },
  normal: { reveal: 1600, hold: 1100, label: '标准' },
  slow:   { reveal: 2400, hold: 1800, label: '🐢 慢' },
};
const RPS_SPEED_ORDER = ['slow', 'normal', 'fast'];
const savedSpeed = localStorage.getItem('rpsSpeed');
let rpsSpeedKey = (savedSpeed && RPS_SPEEDS[savedSpeed]) ? savedSpeed : 'normal';

/* ---------------- 路由 ---------------- */
function showScreen(name) {
  Object.values(screens).forEach((s) => s.classList.remove('active'));
  screens[name].classList.add('active');
  topbar.classList.toggle('hidden', name === 'attract');
  camWrap.classList.toggle('square-mode', name === 'object' || name === 'gesture'); // 物品/手势：摄像头缩成方块
  current = name;
  resetIdle();
}

function stopLoop() {
  if (rafId) cancelAnimationFrame(rafId);
  rafId = null;
}

function goAttract() {
  stopLoop();
  stopCamera();
  clearOverlay();
  hideAllResults();
  showScreen('attract');
}
function goMenu() {
  stopLoop();
  stopCamera();
  clearOverlay();
  hideAllResults();
  showScreen('menu');
}

function hideAllResults() {
  gestureResult.classList.add('hidden');
  objectResult.classList.add('hidden');
  objectHint.classList.add('hidden');
  faceCard.classList.add('hidden');
  rpsPanel.classList.add('hidden');
  rpsPanel.classList.remove('thinking');
  liveLabel.classList.add('hidden');
}

/* ---------------- 空闲回吸引屏（加载中不触发） ---------------- */
function resetIdle(ms) {
  if (idleTimer) clearTimeout(idleTimer);
  if (current === 'attract' || isLoading) return;
  const t = ms || IDLE_MS;
  idleTimer = setTimeout(() => {
    if (current !== 'attract' && !isLoading) goAttract();
  }, t);
}
['click', 'touchstart'].forEach((ev) =>
  document.addEventListener(ev, () => { if (current !== 'attract' && !isLoading) resetIdle(); }, { passive: true })
);

/* ---------------- 进入各模式（镜子先出，模型后台加载） ---------------- */
onBadgeBack(() => {
  loadToken++; // 使进行中的加载失效
  isLoading = false;
  hideBadge();
  goMenu();
});

async function enterMode(mode) {
  const token = ++loadToken;
  isLoading = true;
  gestureReady = false;
  showBadge('正在启动摄像头…');        // 先给可见反馈
  playVoice('loading');                // 语音：正在准备摄像头，请稍等
  try { playPop(); } catch (e) {}      // 音效失败不影响主流程
  try {
    await withTimeout(startCamera(), 20000, '摄像头启动超时——权限框可能没弹出，或被其它程序占用');
  } catch (err) {
    isLoading = false;
    // 用页面内可见报错，不依赖可能被屏蔽的原生 alert
    showBadgeError('摄像头启动失败：' + err.message);
    playVoice('camfail');   // 语音：摄像头没有打开，请允许使用摄像头
    // 排查指引较长，留足阅读时间（点「返回」可立即离开）
    setTimeout(() => { if (token === loadToken) goMenu(); }, 12000);
    return;
  }
  // 摄像头已就绪 → 立刻切到对应界面，镜子（cam-wrap）已在背景显示
  showScreen(mode);
  showBadge('正在加载 AI 模型…（首次约 30–60 秒，之后有缓存会很快）');
  try {
    if (mode === 'gesture') await initGesture();
    else if (mode === 'object') await initObject();
    else if (mode === 'face') await initFace();
    if (token !== loadToken) return; // 已被「返回」取消
    hideBadge();
    isLoading = false;
    if (mode === 'gesture') enterGesture();
    else if (mode === 'object') enterObject();
    else if (mode === 'face') enterFace();
  } catch (e) {
    if (token !== loadToken) return;
    isLoading = false;
    console.error(e);
    showBadgeError('加载失败：' + e.message);
    setTimeout(() => { if (token === loadToken) goMenu(); }, 4500);
  }
}

/* ---------------- 手势模式 + 猜拳人机对战 ---------------- */
let gBuffer = [];
let gConfirmed = null;
const RPS_MAP = { 石头: '✊', 剪刀: '✌️', 布: '✋' };
const RPS_NAMES = ['石头', '剪刀', '布'];
const REVEAL_BEAT = 460; // 出拳后停顿：让双方看清出招，再报胜负（无语音，保持紧凑）

// 猜拳状态机：idle(空闲) → count(倒计时,可换招) → reveal(揭晓) → rest(等比势开下一局) → over(一轮结束)
let rpsPhase = 'idle';
let countdownName = null;     // 倒计时中实时捕捉的手势（出拳瞬间定胜负）
let lastRoundGesture = null;  // 上一局出的手势
let rpsArmed = false;         // 是否已“换招/松手”重新武装，允许开下一局（防僵尸手连开）
let rpsTimer = null;          // 揭晓→休息 过渡计时
let countdownTimer = null;    // 3-2-1 倒计时计时
let freezeTimer = null;       // 定格帧显示计时
let rpsScore = { you: 0, cpu: 0, tie: 0 };
let rpsRound = 0;             // 已打完的有效局数（平局不计，重打）
let rpsStreak = 0;            // 连胜计数（用于「连赢 N 局」彩蛋）
let rpsBestStreak = 0;        // 本轮最长连胜（结算战绩用）
let lastJudgeText = '';       // 本局判定文案（供测试读取；休息提示会覆盖 outcome）
let judgeTs = 0;              // 判定发生时刻（用于「玩家一换招就抢开下一局」的最短展示判断）
let matchOverFlag = false;    // 本轮是否已分胜负（分胜负时不允许抢开，要弹结算）
const rpsNext = document.getElementById('rps-next');
const rpsStart = document.getElementById('rps-start');
let nudgeTimer = null;        // 久不出拳的催促计时
let nudgeLevel = 0;           // 催促等级（0 未催促，1 轻催，2+ 强催）
let NUDGE_DELAY = 3000;       // 多久不出拳开始提醒（测试可调小，免得真等）
const NUDGE_REPEAT = 5000;    // 强催之后的重复间隔
let nextLocked = false;       // 胶囊文案是否被主流程接管（如「换个手势」提示优先于催促）

/* —— 「下一把」提示胶囊：一把打完立刻提示，久不出拳逐级催促 —— */
const NUDGE_STEPS = [
  '✋ 把手举到镜头前，比个 ✊ ✌️ ✋',
  '🙌 挥一挥手，我在这儿等你～',
  '👀 镜头找找你的手，比个石头试试',
  '🤚 大胆一点，把手伸进画面里！',
];
function setNextTip(text, lock) {
  nextLocked = !!lock;
  if (!rpsNext) return;
  if (rpsNext.textContent !== text) rpsNext.textContent = text;
  rpsNext.classList.remove('hidden');
}
function hideNext() {
  nextLocked = false;
  if (rpsNext) { rpsNext.classList.add('hidden'); rpsNext.classList.remove('urgent'); }
}
function stopNudge() {
  if (nudgeTimer) { clearTimeout(nudgeTimer); nudgeTimer = null; }
  nudgeLevel = 0;
}
// 久不出拳 → 逐级提醒：先柔后强，之后每 5s 循环一次，避免站着干等不知道要干嘛
function startNudge() {
  stopNudge();
  const run = () => {
    if (!nextLocked) {
      nudgeLevel += 1;
      const text = NUDGE_STEPS[Math.min(nudgeLevel - 1, NUDGE_STEPS.length - 1)];
      if (rpsNext) {
        if (rpsNext.textContent !== text) rpsNext.textContent = text;
        rpsNext.classList.remove('hidden');
        rpsNext.classList.toggle('urgent', nudgeLevel >= 2);
      }
      if (nudgeLevel === 2) { try { playPop(); } catch (e) {} }
    }
    nudgeTimer = setTimeout(run, nudgeLevel >= 2 ? NUDGE_REPEAT : Math.max(150, NUDGE_DELAY));
  };
  nudgeTimer = setTimeout(run, Math.max(150, NUDGE_DELAY));
}

/* —— 赛制：局数只给单数（先赢多数者胜）；0 = ∞ 练手，不计轮次 —— */
const RPS_BEST_OPTIONS = [3, 5, 7, 9, 11, 0];
const savedBest = parseInt(localStorage.getItem('rpsBest') ?? '0', 10);
let rpsBestOf = RPS_BEST_OPTIONS.includes(savedBest) ? savedBest : 0;
const needWin = () => (rpsBestOf === 0 ? Infinity : Math.ceil(rpsBestOf / 2));

/* —— 电脑台词（拟人化彩蛋，让对战有来有回）—— */
const TALK_READY = ['我准备好了！', '这次一定赢你 😼', '剪刀还是布呢…', '看招——！', '别紧张，我也紧张', '石头最稳了吧？', '我猜你会出布 😏'];
const TALK_WIN = ['赢啦！再来？', '我可不是随便的电脑 😎', '手感来了！', '下一局我让你…才怪'];
const TALK_LOSE = ['不算不算，再来！', '你运气也太好了 😤', '下一局我认真了', '可恶，被你猜到了'];
const TALK_TIE = ['心有灵犀呀 🤝', '同款手势！再来', '再来一次！'];
const pick = (arr) => arr[(Math.random() * arr.length) | 0];

const rpsScoreEl = document.getElementById('rps-score');
const rpsRoundEl = document.getElementById('rps-round');
const rpsTalkEl = document.getElementById('rps-talk');
const btnRpsBest = document.getElementById('btn-rps-best');
const rpsPicks = document.getElementById('rps-picks');
const rpsFinal = document.getElementById('rps-final');
const rfEmoji = document.getElementById('rf-emoji');
const rfTitle = document.getElementById('rf-title');
const rfSub = document.getElementById('rf-sub');
const rfNote = document.getElementById('rf-note');
const rfStats = document.getElementById('rf-stats');
const rpsSideYou = document.getElementById('rps-side-you');
const rpsSideCpu = document.getElementById('rps-side-cpu');

// 胜负仪式感：胜方那侧升奖杯 + 发光，败方变灰（两侧展示，不占中间摄像头）
function markWinLose(result) {
  const clear = (el) => el.classList.remove('win', 'lose');
  clear(rpsSideYou); clear(rpsSideCpu);
  if (result === 'win') { rpsSideYou.classList.add('win'); rpsSideCpu.classList.add('lose'); }
  else if (result === 'lose') { rpsSideCpu.classList.add('win'); rpsSideYou.classList.add('lose'); }
}
const btnRfAgain = document.getElementById('btn-rf-again');
const btnRfEnd = document.getElementById('btn-rf-end');
const freezeCanvas = document.getElementById('freeze');
const gestureGuide = document.querySelector('.gesture-guide');

function updateHud() {
  if (rpsScoreEl) rpsScoreEl.textContent = `你 ${rpsScore.you} : ${rpsScore.cpu} 电脑`;
  if (rpsRoundEl) {
    const played = rpsScore.you + rpsScore.cpu + rpsScore.tie;
    rpsRoundEl.textContent = rpsBestOf === 0
      ? `∞ 练手模式 · 已打 ${played} 局`
      : `${rpsBestOf} 局 ${needWin()} 胜制 · 第 ${Math.min(rpsRound + 1, rpsBestOf)} 局`;
  }
}
function updateBestBtn() {
  btnRpsBest.textContent = `🎯 局数：${rpsBestOf === 0 ? '∞' : rpsBestOf + ' 局'}`;
  rpsPicks.querySelectorAll('.pick').forEach((b) => {
    b.classList.toggle('on', Number(b.dataset.n) === rpsBestOf);
  });
}
// 开新的一轮：比分/局数清零（切换赛制或点「再来一轮」时调用）
function resetMatch(keepPanel) {
  rpsScore = { you: 0, cpu: 0, tie: 0 };
  rpsRound = 0; rpsStreak = 0; rpsBestStreak = 0;
  markWinLose(null);
  updateHud();
  hideFinal();
  if (!keepPanel) { closeRPS(); return; }
  rpsPhase = 'rest'; rpsArmed = false; gConfirmed = null; gBuffer = [];
  matchOverFlag = false;
  rpsYou.textContent = '❔'; rpsCpu.textContent = '❔';
  rpsOutcome.textContent = '👋 比个手势，开始下一局';
  rpsOutcome.style.color = 'var(--muted)';
  setNextTip(nextRoundTip());   // 新一轮也立刻提示怎么开下一把
  startNudge();
}
function hideFinal() { rpsFinal.classList.add('hidden'); }
function hidePicks() {
  rpsPicks.classList.add('hidden');
  if (gestureGuide) gestureGuide.classList.remove('hidden');
}
function showFinal() {
  rpsPhase = 'over';
  if (rpsTimer) { clearTimeout(rpsTimer); rpsTimer = null; }
  hideNext(); stopNudge();   // 结算横幅接管画面，「下一把」提示让位
  const youWin = rpsScore.you > rpsScore.cpu;
  rfEmoji.textContent = youWin ? '🏆' : '🤖';
  rfTitle.textContent = youWin ? '恭喜你，赢啦！' : '这轮电脑赢了';
  rfSub.textContent = `${rpsScore.you} : ${rpsScore.cpu}`;
  // 战绩条：这一轮打了几局、胜负平、最长连胜
  const streakTxt = rpsBestStreak >= 2 ? ` · 最长连胜 ${rpsBestStreak} 🔥` : '';
  rfStats.textContent = `共 ${rpsRound} 局 · 你胜 ${rpsScore.you} · 电脑 ${rpsScore.cpu} · 平 ${rpsScore.tie}${streakTxt}`;
  rfNote.textContent = `${rpsBestOf} 局 ${needWin()} 胜制 · ${youWin ? '拿下这一轮，厉害！' : '再来一轮，你行的！'}`;
  rpsFinal.classList.remove('hidden');
  rpsTalkEl.textContent = youWin ? pick(TALK_LOSE) : pick(TALK_WIN);
  // 颁奖仪式：号角 + 三波彩带（输的那边保持克制，只放一次提示音）
  confettiBurst();
  if (youWin) {
    try { playFanfare(); } catch (e) {}
    setTimeout(() => confettiBurst(), 300);
    setTimeout(() => confettiBurst(), 720);
  }
  playVoice(youWin ? 'endwin' : 'endlose');   // 语音：这轮你赢啦/电脑赢了，还要再来一局吗？
  resetIdle(120000); // 结算横幅停留给足缓冲（2 分钟），不立刻回首页
}
btnRfAgain.addEventListener('click', () => { try { playPop(); } catch (e) {} resetMatch(true); });
btnRfEnd.addEventListener('click', () => { try { playPop(); } catch (e) {} hideFinal(); closeRPS(); });

// 局数档位：点按钮弹出单数档位条，选完即时生效（比分重置）并记忆
btnRpsBest.addEventListener('click', () => {
  const willShow = rpsPicks.classList.contains('hidden');
  if (willShow) {
    rpsPicks.classList.remove('hidden');
    if (gestureGuide) gestureGuide.classList.add('hidden');
  } else hidePicks();
});
rpsPicks.addEventListener('click', (e) => {
  const b = e.target.closest('.pick');
  if (!b) return;
  const n = Number(b.dataset.n);
  if (!RPS_BEST_OPTIONS.includes(n)) return;
  rpsBestOf = n;
  localStorage.setItem('rpsBest', String(n));
  updateBestBtn();
  hidePicks();
  resetMatch(false);
  try { playPop(); } catch (err) {}
});

function enterGesture() {
  stopLoop();
  hideAllResults();
  gBuffer = []; gConfirmed = null;
  rpsPhase = 'idle'; rpsArmed = false; lastRoundGesture = null; countdownName = null;
  resetMatch(false);
  updateBestBtn();
  hidePicks();
  btnRpsAgain.classList.add('hidden');
  hideNext();
  stopNudge();
  rpsPanel.classList.add('hidden');
  showStartBtn();   // 明确节奏：先按“开始”，第一局才开打
  gestureReady = true;
  loopGesture();
}

function loopGesture() {
  const step = () => {
    const ts = performance.now();
    const res = window.__RPS_TEST_DETECT__
      ? window.__RPS_TEST_DETECT__(video, ts)
      : detectGesture(video, ts);
    if (res && res.hands.length) {
      const top = res.hands[0];
      const lab = labelOf(top.name);
      const isRPS = RPS_NAMES.includes(top.name);
      const panelUp = !rpsPanel.classList.contains('hidden');
      if (!panelUp) {
        liveLabel.textContent = `${lab.emoji} ${lab.text}`;
        liveLabel.classList.remove('hidden');
      } else {
        liveLabel.classList.add('hidden'); // 对战进行中：两侧卡片已展示手势，顶部实时标签隐藏
      }
      // 倒计时/预备阶段：实时反映摄像头看到的手势，玩家可临阵换招
      if ((rpsPhase === 'count' || rpsPhase === 'ready') && isRPS) {
        countdownName = top.name;
        rpsYou.textContent = RPS_MAP[top.name];
      }
      gBuffer.push(top.name);
      if (gBuffer.length > 8) gBuffer.shift();
      evaluateGesture(top.name);
    } else {
      liveLabel.classList.add('hidden');
      gBuffer = [];
    }
    rafId = requestAnimationFrame(step);
  };
  rafId = requestAnimationFrame(step);
}

function evaluateGesture(name) {
  // 统一节奏：猜拳局完全由“开始”按钮 / 自动循环驱动，手势只用于出拳，不再自动开局
  if (rpsPhase === 'count' || rpsPhase === 'reveal' || rpsPhase === 'ready') return;
  const isRPS = RPS_NAMES.includes(name);
  const panelUp = !rpsPanel.classList.contains('hidden');
  if (isRPS) return;            // 猜拳手势不触发开局（避免节奏乱）
  if (panelUp) return;          // 对战/预备中不弹横幅
  if (name === gConfirmed) return;
  gConfirmed = name;
  const lab = labelOf(name);
  showBanner(gestureResult, lab.emoji, lab.text, '识别成功');
  confettiBurst(); playSuccess();
  setTimeout(() => { if (gConfirmed === name) gConfirmed = null; gestureResult.classList.add('hidden'); }, 1900);
}

function showStartBtn() {
  if (!rpsStart) return;
  rpsStart.textContent = '▶ 开始';
  rpsStart.classList.remove('hidden');
  rpsStart.disabled = false;
}
function hideStartBtn() {
  if (rpsStart) rpsStart.classList.add('hidden');
}

// 开始按钮 → 第一局（全套口令）；局间自动走“预备 → 下一局”
function beginRound(isFirst) {
  if (isLoading || !gestureReady) return;  // 加载中/模式未就绪禁止开局：否则倒计时会被 enterGesture→closeRPS 清掉卡死，或陷入无手势「幽灵对战」
  if (rpsPhase === 'count' || rpsPhase === 'reveal' || rpsPhase === 'ready') return;
  resetIdle();                 // 每局重置空闲计时，避免打着打着被踢回首页
  hideStartBtn();
  hideFinal(); hidePicks(); hideNext(); stopNudge();
  btnRpsAgain.classList.remove('hidden');
  markWinLose(null);
  rpsPanel.classList.remove('hidden');
  rpsPanel.classList.remove('hit');

  if (isFirst) {
    startCountdown(true);
    return;
  }
  // 预备：明确停顿，让玩家摆好手势，节奏统一
  rpsPhase = 'ready';
  countdownName = null;                    // 等这一局玩家重新比手势
  rpsPanel.classList.remove('thinking');
  rpsYou.textContent = '❔';
  rpsCpu.textContent = '❔';
  rpsTalkEl.textContent = pick(TALK_READY);
  rpsOutcome.textContent = '⏱ 预备…';
  rpsOutcome.style.color = 'var(--primary-d)';
  // 赛点局播“赛点”语音替代“预备”，并多留一点反应时间
  const mpTip = matchPointTip();
  if (mpTip) {
    playVoice('matchpoint');
    rpsOutcome.textContent = '🔥 赛点…';
  } else {
    playVoice('next');
  }
  if (rpsTimer) clearTimeout(rpsTimer);
  // “预备”本身就是节奏，不再 3-2-1（避免数字与“预备”冲突）
  rpsTimer = setTimeout(() => {
    if (rpsPhase !== 'ready') return;
    if (countdownName) { revealRPS(); return; }
    rpsOutcome.textContent = '👋 没有识别到你的手势哦，请开始';
    rpsOutcome.style.color = 'var(--muted)';
    playVoice('nogesture');
    rpsTimer = setTimeout(() => {
      if (rpsPhase !== 'ready') return;
      rpsPhase = 'idle';
      beginRound(false);
    }, 1600);
  }, mpTip ? 2600 : 1800);
}

// 3-2-1 倒计时 → 出拳（第一局播全套口令，后续不重复）
function startCountdown(isFirst) {
  countdownName = null;                    // 等玩家比手势
  rpsYou.textContent = '❔';
  rpsCpu.textContent = '❔';
  rpsPanel.classList.remove('hidden');
  rpsPanel.classList.add('thinking');
  rpsPanel.classList.remove('hit');
  rpsPhase = 'count';
  markWinLose(null);
  hideNext(); stopNudge(); hideFinal(); hidePicks();
  btnRpsAgain.classList.remove('hidden');
  rpsTalkEl.textContent = pick(TALK_READY);
  const gestureHead = document.querySelector('#screen-gesture .mode-head');
  if (gestureHead) gestureHead.classList.add('hidden');

  const sp = RPS_SPEEDS[rpsSpeedKey];
  const beat = Math.max(240, Math.round(sp.reveal / 3));
  const lead = isFirst ? 2600 : 320; // 第一局等“石头剪刀布 Ready Go”播完再倒数

  if (isFirst) {
    preloadCount();                              // 预算加载三个数字音，保证逐拍不延迟
    playHerald();
    setTimeout(() => playVoice('first'), 320);   // 女声“石头剪刀布，Ready Go！”
    rpsOutcome.textContent = '📣 石头剪刀布 · Ready Go！';
  } else {
    rpsOutcome.textContent = '准备出拳…';
  }
  rpsOutcome.style.color = 'var(--primary-d)';

  if (countdownTimer) { clearInterval(countdownTimer); clearTimeout(countdownTimer); countdownTimer = null; }
  let n = 3;
  const step = () => {
    if (isFirst) playCount(n);   // 逐拍播 3 / 2 / 1，与屏幕数字对齐
    rpsOutcome.textContent = String(n);
    n -= 1;
    if (n > 0) countdownTimer = setTimeout(step, beat);
    else { countdownTimer = null; revealRPS(); }
  };
  countdownTimer = setTimeout(step, lead);
}

// 兼容旧测试入口：__rps.start(name)
function startRPS(triggerName) {
  if (triggerName && RPS_NAMES.includes(triggerName)) { countdownName = triggerName; lastRoundGesture = triggerName; }
  beginRound(true);
}

// 出拳！双方同时揭晓（玩家用倒计时中最后的手势，电脑随机）
function revealRPS() {
  rpsPanel.classList.remove('thinking');
  const userName = countdownName || lastRoundGesture; // 保证是猜拳手势
  if (!userName) {
    // 没看到手势：语音提醒 + 提示重来
    rpsPhase = 'ready';
    rpsOutcome.textContent = '👋 没有识别到你的手势哦，请开始';
    rpsOutcome.style.color = 'var(--muted)';
    playVoice('nogesture');
    if (rpsTimer) clearTimeout(rpsTimer);
    rpsTimer = setTimeout(() => {
      if (rpsPhase !== 'ready') return;
      if (countdownName) { revealRPS(); return; }   // 这期间比了手势，直接出拳
      rpsPhase = 'idle';
      beginRound(false);                             // 还是没手势，重新“预备”
    }, 1600);
    return;
  }
  lastRoundGesture = userName;
  const cpuName = RPS_NAMES[(Math.random() * 3) | 0];
  rpsYou.textContent = RPS_MAP[userName];
  rpsCpu.textContent = RPS_MAP[cpuName];
  rpsOutcome.textContent = '对决！';
  rpsOutcome.style.color = 'var(--primary-d)';
  rpsPhase = 'reveal';

  // 出拳瞬间：定格当前画面 + 冲击波 + 双方手势弹跳，制造「咔嚓」的停顿感
  freezeFrame(REVEAL_BEAT + 260);
  void rpsPanel.offsetWidth;                 // 强制重排，保证每次揭晓都重放动画
  rpsPanel.classList.add('hit');
  setTimeout(() => rpsPanel.classList.remove('hit'), 520);

  // 稍停一下让双方看清出招，再报胜负
  if (rpsTimer) clearTimeout(rpsTimer);
  rpsTimer = setTimeout(() => judgeAndShow(userName, cpuName), REVEAL_BEAT);
}

// 定格帧：把视频当前画面画到覆盖层上（并跟随视频的镜像），短暂盖住动态画面
function freezeFrame(ms) {
  const v = video;
  if (!v || !v.videoWidth || !freezeCanvas) return;
  const r = v.getBoundingClientRect();
  const pr = camWrap.getBoundingClientRect();
  const cv = freezeCanvas;
  cv.style.left = `${r.left - pr.left}px`;
  cv.style.top = `${r.top - pr.top}px`;
  cv.style.width = `${r.width}px`;
  cv.style.height = `${r.height}px`;
  cv.width = Math.max(1, Math.round(r.width));
  cv.height = Math.max(1, Math.round(r.height));
  const c = cv.getContext('2d');
  const sw = v.videoWidth, sh = v.videoHeight;
  const s = Math.max(cv.width / sw, cv.height / sh); // 与 object-fit: cover 一致，避免拉伸变形
  const dw = sw * s, dh = sh * s;
  c.save();
  c.translate(cv.width, 0); c.scale(-1, 1);  // video 是 scaleX(-1) 显示的，定格帧同步镜像
  c.drawImage(v, 0, 0, sw, sh, (cv.width - dw) / 2, (cv.height - dh) / 2, dw, dh);
  c.restore();
  cv.classList.remove('hidden');
  if (freezeTimer) clearTimeout(freezeTimer);
  freezeTimer = setTimeout(() => cv.classList.add('hidden'), ms);
}

function judgeAndShow(userName, cpuName) {
  const r = judgeRPS(userName, cpuName);
  if (r === 'win') {
    rpsScore.you++; rpsStreak++;
    if (rpsStreak > rpsBestStreak) rpsBestStreak = rpsStreak;
    rpsOutcome.textContent = rpsStreak >= 2 ? `🎉 你赢了！连赢 ${rpsStreak} 局 🔥` : '🎉 你赢了！';
    rpsOutcome.style.color = 'var(--green)';
    rpsTalkEl.textContent = pick(TALK_LOSE);
    confettiBurst(); try { playSuccess(); } catch (e) {}
  } else if (r === 'lose') {
    rpsScore.cpu++; rpsStreak = 0;
    rpsOutcome.textContent = '😅 电脑赢了，再来一把！';
    rpsOutcome.style.color = 'var(--coral)';
    rpsTalkEl.textContent = pick(TALK_WIN);
  } else {
    rpsScore.tie++; rpsStreak = 0;
    rpsOutcome.textContent = '🤝 平局，重来一次！';
    rpsOutcome.style.color = 'var(--muted)';
    rpsTalkEl.textContent = pick(TALK_TIE);
    playVoice('tie');   // 平局语音
  }
  if (r !== 'tie') rpsRound++;   // 平局不计局数（N 局制下重打这一局）
  lastJudgeText = rpsOutcome.textContent; // 记录判定那一刻的文案（休息提示会覆盖 outcome）
  updateHud();
  markWinLose(r);                // 胜方那侧升奖杯（两侧展示，不挡中间摄像头）

  // 语音播报胜负（女声）
  if (r === 'win') playVoice('win');
  else if (r === 'lose') playVoice('lose');

  const sp = RPS_SPEEDS[rpsSpeedKey];
  const nw = needWin();
  const matchOver = rpsScore.you >= nw || rpsScore.cpu >= nw;
  matchOverFlag = matchOver;
  judgeTs = performance.now();
  if (rpsTimer) clearTimeout(rpsTimer);
  // 结果展示完 → 自动进入“预备 → 下一局”，节奏统一；本轮结束则弹结算
  rpsTimer = setTimeout(() => {
    if (matchOver) { hideNext(); stopNudge(); showFinal(); return; }
    rpsPhase = 'idle';           // 收尾本局，允许进入下一局的“预备”
    gConfirmed = null;
    gBuffer = [];
    beginRound(false);
  }, matchOver ? 1800 : Math.max(sp.hold, 1800));
}

// 胶囊文案：优先报“赛点/决胜局”，再带上“怎么开下一把”
function nextRoundTip() {
  const t = matchPointTip();
  return t ? `${t} · 👋 比个手势，开始下一把` : '👋 比个手势，开始下一把';
}

// 赛点提示：让玩家知道这一局的分量（非赛点返回空串）
function matchPointTip() {
  const nw = needWin();
  if (nw === Infinity) return '';
  const mp = nw - 1;
  if (rpsScore.you === mp && rpsScore.cpu === mp) return '🔥 决胜局！赢下这局就赢了';
  if (rpsScore.you === mp) return '🔥 赛点！再赢 1 局你就赢了';
  if (rpsScore.cpu === mp) return '⚠️ 赛点！电脑再赢 1 局就赢了';
  return '';
}
function judgeRPS(u, c) {
  if (u === c) return 'tie';
  if ((u === '石头' && c === '剪刀') || (u === '剪刀' && c === '布') || (u === '布' && c === '石头')) return 'win';
  return 'lose';
}
function closeRPS() {
  if (countdownTimer) { clearInterval(countdownTimer); clearTimeout(countdownTimer); countdownTimer = null; }
  if (rpsTimer) { clearTimeout(rpsTimer); rpsTimer = null; }
  if (freezeTimer) { clearTimeout(freezeTimer); freezeTimer = null; }
  if (freezeCanvas) freezeCanvas.classList.add('hidden');
  rpsPanel.classList.remove('thinking');
  rpsPanel.classList.remove('hit');
  gestureResult.classList.add('hidden');
  rpsPanel.classList.add('hidden');
  markWinLose(null);
  hideFinal();
  hidePicks();
  hideNext();
  stopNudge();
  btnRpsAgain.classList.add('hidden');
  const gestureHead = document.querySelector('#screen-gesture .mode-head');
  if (gestureHead) gestureHead.classList.remove('hidden'); // 恢复页头提示
  rpsPhase = 'idle'; rpsArmed = false;
  gConfirmed = null; gBuffer = [];
  showStartBtn();
}
btnRpsAgain.addEventListener('click', closeRPS);

// 开始按钮：第一局由它启动（之后每局自动“预备 → 开始”）
if (rpsStart) {
  rpsStart.addEventListener('click', () => {
    if (rpsPhase !== 'idle') return;
    try { playPop(); } catch (e) {}
    beginRound(true);
  });
}

// 节奏档位切换：点击循环切换，下一局即时生效，并记忆偏好
function updateSpeedBtn() {
  btnRpsSpeed.textContent = `⚙ 节奏：${RPS_SPEEDS[rpsSpeedKey].label}`;
}
btnRpsSpeed.addEventListener('click', () => {
  const i = RPS_SPEED_ORDER.indexOf(rpsSpeedKey);
  rpsSpeedKey = RPS_SPEED_ORDER[(i + 1) % RPS_SPEED_ORDER.length];
  localStorage.setItem('rpsSpeed', rpsSpeedKey);
  updateSpeedBtn();
});
updateSpeedBtn();
updateBestBtn();

/* ---------------- 物品模式（实时识别） ---------------- */
let objBuf = [];        // 最近若干帧的 top1 名称，用于稳定判断
let objBest = null;     // 当前稳定结论 {name, score}
let objThrottled = 0;   // 识别节流时间戳

function enterObject() {
  stopLoop();
  hideAllResults();
  objBuf = []; objBest = null; objThrottled = 0;
  loopObject();
}

async function loopObject() {
  const step = async () => {
    const ts = performance.now();
    if (ts - objThrottled > 180) {     // 约 5fps，省电且减少抖动
      objThrottled = ts;
      const list = window.__BOOTH_TEST_CLASSIFY__
        ? window.__BOOTH_TEST_CLASSIFY__(video, ts)
        : await classifyVideo(video, ts);
      if (list && list.length) {
        const top = list[0];
        if (top.score >= MIN_CONF) {
          objBuf.push(top.name);
          if (objBuf.length > 6) objBuf.shift();
          const stable = objBuf.length >= 4 && objBuf.slice(-4).every((x) => x === top.name);
          if (stable) { objBest = top; showObjectResult(list); hideObjHint(); }
        } else {
          objBuf = [];
          showObjHint('把物品放进框内，靠近一点 🔍');
        }
      } else {
        objBuf = [];
      }
    }
    rafId = requestAnimationFrame(step);
  };
  rafId = requestAnimationFrame(step);
}

function showObjHint(text) {
  objectResult.classList.add('hidden');
  objectHint.textContent = text;
  objectHint.classList.remove('hidden');
}
function hideObjHint() { objectHint.classList.add('hidden'); }

// 「拍照留念」：定格当前画面 + 高亮这一刻的结论 + 庆祝
btnShoot.addEventListener('click', () => {
  if (isLoading) return;
  if (!objBest) { showObjHint('先让镜头看清物品再拍哦 🔍'); return; }
  freezeFrame(900);
  showObjectResult([objBest]);
  confettiBurst(); playSuccess();
});

/* ---------------- 人脸模式（多人 + 入框引导 + 纪念卡） ---------------- */
let facePresent = false;  // 当前是否已有合格人脸在场（用于「每次入场只计一次」）
let lastCountTs = 0;
let faceCount = 0;

const FACE_TITLES = ['探索小达人', '科技小新星', '未来发明家', 'AI 体验官', '智慧小博士', '创意小天才', '好奇小问号', '实验小能手'];

function enterFace() {
  stopLoop();
  hideAllResults();
  facePresent = false; lastCountTs = 0; faceCount = 0;
  faceCounter.textContent = `今日已打卡：0 次`;
  faceCard.classList.add('hidden');
  showFaceGuide('站到镜头前，把脸对准圆圈 😊');
  loopFace();
}

function showFaceGuide(text) {
  if (faceGuide.textContent !== text) faceGuide.textContent = text;
  faceGuide.classList.remove('hidden');
}

function loopFace() {
  const step = () => {
    const ts = performance.now();
    const dets = window.__BOOTH_TEST_DETECT__
      ? window.__BOOTH_TEST_DETECT__(video, ts)
      : detectFace(video, ts);
    if (dets === null) { rafId = requestAnimationFrame(step); return; }
    if (dets && dets.length) {
      drawFaceRings(dets);
      const good = dets.filter((d) => d.quality.ok);
      if (good.length) {
        faceGuide.classList.add('hidden');
        // 上升沿 + 防抖：每次「入场」只计一次（按当场人数 +N），停留/抖动不重复计数
        if (!facePresent && ts - lastCountTs > 1500) {
          facePresent = true;
          faceCount += good.length;
          lastCountTs = ts;
          faceCounter.textContent = `今日已打卡：${faceCount} 次`;
          stampCard(good.length);
        }
      } else {
        facePresent = false;
        // 有脸但不合格 → 取最靠中心那张脸的引导文案
        let best = dets[0]; let bestScore = Infinity;
        for (const d of dets) {
          const s = Math.abs(d.box.originX + d.box.width / 2 - 0.5) + Math.abs(d.box.originY + d.box.height / 2 - 0.5);
          if (s < bestScore) { bestScore = s; best = d; }
        }
        showFaceGuide(best.quality.guide);
      }
    } else {
      facePresent = false;
      clearOverlay();
      showFaceGuide('站到镜头前，把脸对准圆圈 😊');
    }
    rafId = requestAnimationFrame(step);
  };
  rafId = requestAnimationFrame(step);
}

// 打卡成功：生成纪念卡（纯浏览器生成，不存储）+ 印章动画 + 撒花
function stampCard(n) {
  const now = new Date();
  fcTitle.textContent = FACE_TITLES[(Math.random() * FACE_TITLES.length) | 0];
  fcMeta.textContent = `${now.toLocaleDateString('zh-CN')} ${now.toLocaleTimeString('zh-CN')}` +
    (n > 1 ? ` · ${n} 人一起打卡` : '');
  faceCard.classList.remove('hidden');
  faceCard.classList.remove('fc-pop'); void faceCard.offsetWidth; faceCard.classList.add('fc-pop');
  confettiBurst(); playSuccess();
  if (faceCard._timer) clearTimeout(faceCard._timer);
  faceCard._timer = setTimeout(() => faceCard.classList.add('hidden'), 6000);
}

/* ---------------- 通用横幅 ---------------- */
function showBanner(el, emoji, name, sub) {
  el.innerHTML = `<div class="rb-emoji">${emoji}</div><div class="rb-name">${name}</div><div class="rb-sub">${sub}</div>`;
  el.classList.remove('hidden');
}

/* ---------------- 物品识别：前三结果列表 ---------------- */
function showObjectResult(list) {
  const rows = list.map((p, i) => {
    const pct = Math.round(p.score * 100);
    return `<div class="or-row${i === 0 ? ' top' : ''}">
      <span class="or-rank">${i + 1}</span>
      <span class="or-name">${p.name}</span>
      <span class="or-bar"><i style="width:${pct}%"></i></span>
      <span class="or-pct">${pct}%</span>
    </div>`;
  }).join('');
  objectResult.innerHTML = `<div class="or-title">🔍 最可能的结果</div>${rows}`;
  objectResult.classList.remove('hidden');
}

/* ---------------- 事件绑定 ---------------- */
document.getElementById('btn-start').addEventListener('click', () => { playPop(); showScreen('menu'); });
document.querySelectorAll('.mode-card').forEach((c) =>
  c.addEventListener('click', () => enterMode(c.dataset.mode))
);
btnBack.addEventListener('click', () => {
  if (isLoading) { loadToken++; isLoading = false; hideBadge(); goMenu(); return; }
  if (current === 'menu') goAttract();
  else goMenu();
});

/* —— 自动化测试 seam：仅在 window.__RPS_TEST__ 为真时暴露内部函数，生产零副作用 —— */
if (typeof window !== 'undefined' && window.__RPS_TEST__) {
  window.__rps = {
    start: startRPS,
    phase: () => rpsPhase,
    score: () => ({ ...rpsScore }),
    outcome: () => rpsOutcome.textContent,
    lastJudge: () => lastJudgeText,
    you: () => rpsYou.textContent,
    cpu: () => rpsCpu.textContent,
    panelHidden: () => rpsPanel.classList.contains('hidden'),
    thinking: () => rpsPanel.classList.contains('thinking'),
    hit: () => rpsPanel.classList.contains('hit'),
    best: () => rpsBestOf,
    round: () => rpsRound,
    streak: () => rpsStreak,
    hud: () => (rpsRoundEl ? rpsRoundEl.textContent : ''),
    talk: () => (rpsTalkEl ? rpsTalkEl.textContent : ''),
    finalHidden: () => rpsFinal.classList.contains('hidden'),
    finalText: () => `${rfEmoji.textContent}|${rfTitle.textContent}|${rfSub.textContent}|${rfNote.textContent}`,
    finalStats: () => (rfStats ? rfStats.textContent : ''),
    winSide: () => (rpsSideYou.classList.contains('win') ? 'you'
      : rpsSideCpu.classList.contains('win') ? 'cpu' : ''),
    loseSide: () => (rpsSideYou.classList.contains('lose') ? 'you'
      : rpsSideCpu.classList.contains('lose') ? 'cpu' : ''),
    trophyVisible: () => {
      const t = document.querySelector('.rps-side.win .rps-trophy');
      if (!t) return false;
      const cs = getComputedStyle(t);
      return cs.opacity !== '0' && cs.display !== 'none' && cs.visibility !== 'hidden';
    },
    trophyRect: () => {
      const t = document.querySelector('.rps-side.win .rps-trophy');
      if (!t) return null;
      const r = t.getBoundingClientRect();
      return { l: Math.round(r.left), r: Math.round(r.right), t: Math.round(r.top), b: Math.round(r.bottom) };
    },
    picksHidden: () => rpsPicks.classList.contains('hidden'),
    freezeShown: () => !freezeCanvas.classList.contains('hidden'),
    setBest: (n) => { rpsBestOf = n; updateHud(); updateBestBtn(); },
    reset: () => resetMatch(true),
    /* —— 连贯性（下一把提示 / 催促）—— */
    nextHidden: () => (rpsNext ? rpsNext.classList.contains('hidden') : true),
    nextText: () => (rpsNext ? rpsNext.textContent : ''),
    nextUrgent: () => !!(rpsNext && rpsNext.classList.contains('urgent')),
    nudgeLevel: () => nudgeLevel,
    armed: () => rpsArmed,
    matchOverFlag: () => matchOverFlag,
    // 把“多久不出拳算久”压到毫秒级，测试不用真等 3 秒
    setNudgeDelay: (ms) => { NUDGE_DELAY = ms; },
    triggerNudgeNow: () => { startNudge(); },
    holdMs: () => RPS_SPEEDS[rpsSpeedKey].hold,
    // 注入手势识别结果，端到端驱动状态机（生产零副作用）
    setDetect: (fn) => { window.__RPS_TEST_DETECT__ = fn; },
    setSpeed: (k) => { if (RPS_SPEEDS[k]) rpsSpeedKey = k; },
    /* —— 节奏：开始按钮 / 女声 —— */
    startBtnHidden: () => (rpsStart ? rpsStart.classList.contains('hidden') : true),
    clickStart: () => { if (rpsStart) rpsStart.click(); },
    voiceLog: () => (window.__voiceLog || []),
  };
}

/* —— 展台测试 seam：仅在 window.__BOOTH_TEST__ 为真时暴露内部函数，生产零副作用 —— */
if (typeof window !== 'undefined' && window.__BOOTH_TEST__) {
  window.__booth = {
    enterObject, enterFace, stampCard, showObjectResult, showObjHint,
    faceCount: () => faceCount,
    faceCardHidden: () => faceCard.classList.contains('hidden'),
    faceTitle: () => fcTitle.textContent,
    faceMeta: () => fcMeta.textContent,
    guideText: () => faceGuide.textContent,
    guideHidden: () => faceGuide.classList.contains('hidden'),
    objBest: () => (objBest ? { ...objBest } : null),
    objResultHidden: () => objectResult.classList.contains('hidden'),
    objHintHidden: () => objectHint.classList.contains('hidden'),
    objHintText: () => objectHint.textContent,
    setFaceDetect: (fn) => { window.__BOOTH_TEST_DETECT__ = fn; },
    setObjClassify: (fn) => { window.__BOOTH_TEST_CLASSIFY__ = fn; },
  };
}

/* —— 自诊断标记：主脚本初始化完成（index.html 的「脚本未就绪」提示据此判断） —— */
window.__APP_READY = true;
