// mediapipe.js —— 统一加载层
// 本地 vendor 优先（展台离线可用，规避国内无法访问 googleapis/jsdelivr 的问题）；
// 若本地缺失则回退 CDN；GPU 委托失败自动降级 CPU；所有模型创建均带超时保护。

const LOCAL_BUNDLE = new URL('../vendor/mediapipe/vision_bundle.js', import.meta.url).href;
const CDN_BUNDLE = 'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.18/vision_bundle.mjs';

export const LOCAL_WASM = new URL('../vendor/mediapipe/wasm', import.meta.url).href;
export const CDN_WASM = 'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.18/wasm';

// 模型路径：本地优先，回退 CDN
export const MODELS = {
  hand: {
    local: new URL('../vendor/mediapipe/hand_landmarker.task', import.meta.url).href,
    cdn: 'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task',
  },
  face: {
    local: new URL('../vendor/mediapipe/face_landmarker.task', import.meta.url).href,
    cdn: 'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task',
  },
  object: {
    local: new URL('../vendor/mediapipe/efficientnet_lite0.tflite', import.meta.url).href,
    cdn: 'https://storage.googleapis.com/mediapipe-models/image_classifier/efficientnet_lite0/int8/1/efficientnet_lite0.tflite',
  },
};

let _mod = null;
let _useCDN = false;

export async function getVision() {
  if (_mod) return _mod;
  try {
    _mod = await import(/* @vite-ignore */ LOCAL_BUNDLE);
    _useCDN = false;
  } catch (e) {
    console.warn('[mediapipe] 本地 bundle 加载失败，回退 CDN：', e);
    _mod = await import(/* @vite-ignore */ CDN_BUNDLE);
    _useCDN = true;
  }
  return _mod;
}

export function usingCDN() {
  return _useCDN;
}

export async function getFileset() {
  const { FilesetResolver } = await getVision();
  try {
    return await FilesetResolver.forVisionTasks(LOCAL_WASM);
  } catch (e) {
    console.warn('[mediapipe] 本地 wasm 加载失败，回退 CDN：', e);
    return await FilesetResolver.forVisionTasks(CDN_WASM);
  }
}

export function modelPath(key) {
  return _useCDN ? MODELS[key].cdn : MODELS[key].local;
}

// GPU 失败自动降级 CPU
export async function createModel(createFn) {
  try {
    return await createFn('GPU');
  } catch (e) {
    console.warn('[mediapipe] GPU 委托失败，回退 CPU：', e);
    return await createFn('CPU');
  }
}

// 超时保护：避免任何网络/模型问题导致界面永久转圈
export function withTimeout(promise, ms, msg) {
  let timer;
  const timeout = new Promise((_, reject) =>
    (timer = setTimeout(() => reject(new Error(msg || '加载超时')), ms))
  );
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}
