// face.js —— 人脸打卡（仅实时检测，绝不存储）
// 使用 MediaPipe FaceLandmarker 检测人脸关键点，框出人脸范围画绿色光圈。
// 画面只在本地处理，不拍摄、不保存、不上传任何数据。
// 支持多人（最多 5 张脸），并对每张脸评估「是否居中、是否够大」用于入框引导与防误触。

import { getVision, getFileset, modelPath, createModel, withTimeout } from './mediapipe.js';

let detector = null;
const MAX_FACES = 5;

export async function initFace() {
  if (detector) return;
  const { FaceLandmarker } = await getVision();
  const fileset = await getFileset();
  detector = await withTimeout(
    createModel((delegate) =>
      FaceLandmarker.createFromOptions(fileset, {
        baseOptions: { modelAssetPath: modelPath('face'), delegate },
        runningMode: 'VIDEO',
        numFaces: MAX_FACES,
      })
    ),
    150000,   // 线上服务器带宽有限（约 3Mbps），首次加载模型可能需 30-60 秒
    '人脸模型加载超时，请检查网络或 vendor 目录是否完整'
  );
}

// 由关键点计算归一化包围盒 {originX, originY, width, height}
function bboxFromLandmarks(lm) {
  let minX = 1, minY = 1, maxX = 0, maxY = 0;
  for (const p of lm) {
    if (p.x < minX) minX = p.x;
    if (p.y < minY) minY = p.y;
    if (p.x > maxX) maxX = p.x;
    if (p.y > maxY) maxY = p.y;
  }
  const pad = 0.08;
  return {
    originX: Math.max(0, minX - pad),
    originY: Math.max(0, minY - pad),
    width: Math.min(1, maxX + pad) - Math.max(0, minX - pad),
    height: Math.min(1, maxY + pad) - Math.max(0, minY - pad),
  };
}

// 评估单张脸是否「合格」（居中且够大），用于决定要不要算一次打卡、并给出引导文案
function faceQuality(box) {
  const cx = box.originX + box.width / 2;
  const cy = box.originY + box.height / 2;
  const centered = Math.abs(cx - 0.5) < 0.22 && Math.abs(cy - 0.5) < 0.22;
  const bigEnough = box.width > 0.26 && box.height > 0.30;
  let guide;
  if (!bigEnough) guide = '靠近一点，让脸大些 🔍';
  else if (!centered) guide = '把脸移入圆圈中央 👈';
  else guide = '';
  return { centered, bigEnough, ok: centered && bigEnough, guide };
}

let lastVideoTime = -1;
// 返回 [{box, quality}]；无视频帧返回 null（上层应跳过这一帧）
export function detect(video, tsMs) {
  if (!detector || video.videoWidth === 0) return [];
  if (video.currentTime === lastVideoTime) return null;
  lastVideoTime = video.currentTime;
  const res = detector.detectForVideo(video, tsMs);
  const lms = res.faceLandmarks || [];
  return lms.map((lm) => {
    const box = bboxFromLandmarks(lm);
    return { box, quality: faceQuality(box) };
  });
}
