// camera.js —— 摄像头共享模块
// 单一 video 元素在三种模式间复用；提供 start/stop 与当前视频帧抓取。

let stream = null;
let starting = false;

export const video = document.getElementById('video');
export const camWrap = document.getElementById('cam-wrap');

export async function startCamera() {
  if (stream) return stream;
  if (starting) return null;
  starting = true;
  try {
    const origin = location.origin;
    if (!window.isSecureContext || origin === 'null' || origin.startsWith('file:')) {
      throw new Error(
        '当前页面不是安全上下文（通常是「应用内预览沙箱」或「file:// 双击打开」导致）。' +
        '请在电脑本机的 Chrome / Edge / Safari 里，于地址栏输入 http://localhost:8080 打开本页。'
      );
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error('当前浏览器不支持摄像头 API（请用最新版 Chrome / Edge / Safari）');
    }
    stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } },
      audio: false,
    });
    video.srcObject = stream;
    await video.play().catch(() => {});
    camWrap.classList.remove('hidden');
    return stream;
  } catch (err) {
    stream = null;
    // 把浏览器的英文报错翻译成中文可操作的提示
    const map = {
      NotFoundError: '未检测到摄像头设备，请连接摄像头后重试。',
      NotReadableError: '摄像头被占用——可能是别的程序、视频软件，或另一个浏览器标签页正在用它。请关掉后重试。',
      TrackStartError: '摄像头启动失败，请重试。',
      OverconstrainedError: '摄像头不支持所请求的分辨率，请重试。',
    };
    if (err && (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError' || err.name === 'SecurityError')) {
      throw new Error(await deniedGuide());
    }
    throw new Error(map[err.name] || err.message || '未知错误');
  } finally {
    starting = false;
  }
}

// 「被拒绝」其实有三种完全不同的成因，逐个给对应解法（一刀切提示会让人白折腾）
async function deniedGuide() {
  // ① 本网址的权限之前被点过「不允许」，浏览器记住了 —— 在浏览器里就能改回来
  let perm = 'unknown';
  try {
    if (navigator.permissions && navigator.permissions.query) {
      perm = (await navigator.permissions.query({ name: 'camera' })).state; // granted|prompt|denied
    }
  } catch (e) { /* 某些浏览器不支持 camera 权限查询，忽略 */ }

  // ② 页面被嵌在 iframe / 预览面板里 —— 这类环境通常根本不给摄像头
  let framed = false;
  try { framed = window.top !== window.self; } catch (e) { framed = true; }

  if (framed) {
    return '页面被嵌在预览窗口里，这类环境通常不给摄像头权限。' +
      '请在电脑本机浏览器（Chrome / Edge / Safari）的地址栏输入网址直接打开，不要用预览面板。';
  }
  if (perm === 'denied') {
    return '本网址的摄像头权限之前被点过「不允许」，浏览器已经记住了。' +
      '① 点地址栏左侧的 🔒 或相机图标 → ② 把「摄像头」改成「允许」→ ③ 按 Cmd+R 刷新页面';
  }
  // ③ 权限框根本没弹出 → 多半是系统级禁用了浏览器的摄像头，或已被别的程序占用
  return '没有弹出授权框，通常是系统层面禁用了浏览器摄像头：' +
    '① macOS 请打开「系统设置 → 隐私与安全性 → 摄像头」，把浏览器勾上；' +
    'iPad/iPhone 请到「设置 → Safari/Chrome → 相机」打开 → ② 回到本页重试。' +
    '（若摄像头正被视频会议等软件占用，也会这样，先关掉它们）';
}

export function stopCamera() {
  if (stream) {
    stream.getTracks().forEach((t) => t.stop());
    stream = null;
  }
  video.srcObject = null;
  camWrap.classList.add('hidden');
}

// 抓取当前帧为 image 元素（用于物品识别分类）
// 只取画面中央的正方形（与取景框一致），让物品占满画面、提升识别率
export function captureFrame() {
  const vw = video.videoWidth || 640;
  const vh = video.videoHeight || 480;
  const side = Math.min(vw, vh);
  const sx = Math.round((vw - side) / 2);
  const sy = Math.round((vh - side) / 2);
  const canvas = document.createElement('canvas');
  canvas.width = side; canvas.height = side;
  const ctx = canvas.getContext('2d');
  // 视频已镜像显示，但分类对镜像不敏感，直接用原始中央方块即可
  ctx.drawImage(video, sx, sy, side, side, 0, 0, side, side);
  const img = new Image();
  img.src = canvas.toDataURL('image/jpeg', 0.92);
  return img;
}
