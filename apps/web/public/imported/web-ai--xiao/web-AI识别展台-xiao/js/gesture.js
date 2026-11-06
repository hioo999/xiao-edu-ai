// gesture.js —— 手势识别（MediaPipe HandLandmarker + 几何规则）
// 支持：举手 / OK / 石头 / 剪刀 / 布

import { getVision, getFileset, modelPath, createModel, withTimeout } from './mediapipe.js';

let landmarker = null;

export async function initGesture() {
  if (landmarker) return;
  const { HandLandmarker } = await getVision();
  const fileset = await getFileset();
  landmarker = await withTimeout(
    createModel((delegate) =>
      HandLandmarker.createFromOptions(fileset, {
        baseOptions: { modelAssetPath: modelPath('hand'), delegate },
        runningMode: 'VIDEO',
        numHands: 2,
      })
    ),
    150000,   // 线上服务器带宽有限（约 3Mbps），首次加载模型可能需 30-60 秒
    '手势模型加载超时，请检查网络或 vendor 目录是否完整'
  );
}

function d(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

function fingersUp(lm) {
  const w = lm[0];
  return {
    thumb: d(lm[4], w) > d(lm[3], w) * 1.12,
    index: d(lm[8], w) > d(lm[6], w) * 1.12,
    middle: d(lm[12], w) > d(lm[10], w) * 1.12,
    ring: d(lm[16], w) > d(lm[14], w) * 1.12,
    pinky: d(lm[20], w) > d(lm[18], w) * 1.12,
  };
}

export function classifyHand(lm) {
  const e = fingersUp(lm);
  const okLoop = d(lm[4], lm[8]) < 0.07;
  const open = e.index && e.middle && e.ring && e.pinky;
  const fist = !e.index && !e.middle && !e.ring && !e.pinky;
  const scissors = e.index && e.middle && !e.ring && !e.pinky;
  const raised = lm[0].y < 0.5;

  if (okLoop && e.middle && e.ring && e.pinky) return 'OK';
  if (open && raised) return '举手';
  if (open) return '布';
  if (fist) return '石头';
  if (scissors) return '剪刀';
  return '手';
}

const LABELS = {
  举手: { emoji: '🙋', text: '举手' },
  OK: { emoji: '👌', text: 'OK' },
  石头: { emoji: '✊', text: '石头' },
  剪刀: { emoji: '✌️', text: '剪刀' },
  布: { emoji: '✋', text: '布' },
  手: { emoji: '🖐️', text: '手' },
};

export function labelOf(name) {
  return LABELS[name] || { emoji: '🖐️', text: name };
}

let lastVideoTime = -1;
export function detect(video, tsMs) {
  if (!landmarker || video.videoWidth === 0) return { hands: [] };
  if (video.currentTime === lastVideoTime) return null;
  lastVideoTime = video.currentTime;
  const res = landmarker.detectForVideo(video, tsMs);
  const hands = (res.landmarks || []).map((lm) => ({ name: classifyHand(lm), lm }));
  return { hands };
}
