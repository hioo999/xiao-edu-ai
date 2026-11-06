# AI 图像识别展台

面向校园科技节 / 科普活动的浏览器端 AI 互动展台。平板、笔记本均可运行，**所有推理都在本机完成，画面与人脸不出设备**。

---

## 一、项目简介
一个「上手 10 秒就能玩、排队体验效果好」的 AI 图像识别展台，包含三大玩法：
1. **手势识别**：实时识别 举手 / OK / 石头剪刀布，并对战电脑
2. **物品识别**：拍照立刻识别名称（默认通用模型，可换自定义卡片）
3. **人脸打卡**：仅现场实时演示，检测到人脸即「打卡成功」，不拍摄、不存储、不上传

---

## 二、功能特性
- 吸引屏自动循环，一句话 + 一个按钮即可开始
- 三种模式一键切换，触屏 / 鼠标双兼容
- 手势稳定 0.5 秒去抖，命中即撒花 + 音效；手势模式内置「跟学手势」引导面板
- 加载时镜子（摄像头画面）立即可见，模型后台加载，不再出现「转圈卡死」
- 石头剪刀布对战电脑，提升围观与排队趣味：
  - 「预备…3→2→1→出拳！」真倒计时，倒计时中可临阵换招，双方同时揭晓
  - 局数自由设定（3/5/7/9/11 全单数 + ∞ 练手），N 局 N 分之 N 胜制，平局不计局数
  - 赛点/决胜局提示、连胜彩蛋、一轮结束结算横幅（再来一轮 / 结束对战）
  - 出拳瞬间定格帧 + 冲击波 + 手势弹跳动画；电脑拟人化台词
  - 节奏三档（快/标准/慢）与局数偏好 localStorage 记忆
- 人脸打卡仅内存计数（刷新即清零，绝不落盘）
- 30 秒无操作自动回到吸引屏，适合无人值守

---

## 三、使用场景
- 校园科技节、班级活动（小学生为主，趣味 + 卡通 + 简单）
- 科技馆 / 博物馆科普展（各年龄段，专业但不晦涩）
- 商场 / 品牌推广快闪（酷炫、短时冲击）
- 企业发布会技术能力展示

---

## 四、技术栈
| 能力 | 方案 | 说明 |
|------|------|------|
| 整体 | 纯前端静态站点（HTML/CSS/JS，无后端） | 零服务器成本，平板直接打开 |
| 摄像头 | `getUserMedia` | 需 https 或 localhost |
| 手势 | MediaPipe Tasks Vision · HandLandmarker | 取 21 关键点，几何规则判定 举手/OK/石头/剪刀/布 |
| 物品 | MediaPipe Tasks Vision · ImageClassifier（EfficientNet） | 通用分类，常见水果/动物/文具中文映射 |
| 人脸 | MediaPipe Tasks Vision · FaceLandmarker | 仅检测人脸框，不取特征 |
| 模型 | **已全部下载到 `vendor/`，本地加载** | 不依赖 googleapis / jsdelivr，国内展台离线可用 |
| 视觉 | 原生 CSS + Canvas 撒花 | 轻量 |
| 音效 | WebAudio 合成 | 无需音频文件 |

**为什么全客户端 + 本地模型**：隐私天然合规、零服务器、平板直开；且规避了国内无法访问 `storage.googleapis.com`（模型原托管域）导致的「加载后永久转圈」问题。所有 AI 模型已随项目离线打包在 `vendor/`。

---

## 五、快速开始
```bash
# 在项目目录起一个本地服务（必须用 http，不能用 file:// 双击）
cd web-AI识别展台-xiao
python3 -m http.server 8080
# 浏览器打开 http://localhost:8080
```
- **模型已全部在 `vendor/` 本地打包，无需联网、无 CDN 依赖**，打开即用。
- 摄像头受浏览器安全策略限制：必须用 `http://localhost`（或 https）打开，**不能用 file:// 双击、也不能用应用内预览面板**（会报 `Invalid security origin`）。
- 授权摄像头后，点「开始体验」→ 选玩法即可。加载模型约 1–3 秒，期间顶部显示「正在加载 AI 模型…」，可随时点「返回」。
- 若模型加载失败，会明确提示原因并自动返回菜单，不会再出现「永久转圈」。

---

## 六、隐私与合规
- 全部推理在**本机浏览器**完成，视频帧**不出设备**。
- 人脸模式**只检测、不拍摄、不保存、不上传**任何图像或特征；计数为内存变量，刷新即清零。
- 页面显著位置常驻「🔒 本地实时 · 不存储」标识。
- 适用于 K-12 等活动场景，规避人脸数据收集风险。

---

## 七、离线部署（已内置，展台必做）
所有依赖与模型已随项目下载到 `vendor/`，**完全无需联网**，适合国内展台：
```
vendor/
  mediapipe/
    vision_bundle.js        # MediaPipe Tasks Vision（手势/物品/人脸共用）
    wasm/                   # wasm 推理引擎
    hand_landmarker.task    # 手势模型
    face_landmarker.task    # 人脸检测模型
    efficientnet_lite0.tflite # 物品识别（ImageNet 通用分类）
  tm/                      # Teachable Machine 运行时（已本地化：tf.min.js 3.21.0 + tm-image.min.js 0.8.5，离线可用）
```
部署只需：把整个 `web-AI识别展台-xiao` 目录拷到展台电脑 → `python3 -m http.server 8080` → 浏览器开 `http://localhost:8080`。
> 注意：`vendor/` 目录必须随项目一起拷贝，缺任何一个文件都会触发「回退 CDN → 国内网络失败」。

---

## 八、自定义模型（物品识别进阶 · 认你自己的卡片）
通用 ImageNet 模型对**手绘卡片 / 插画**经常认错（它是在真实照片上训练的）。要认得准，用 Teachable Machine 训练你自己的卡片：
1. 打开 https://teachablemachine.withgoogle.com →「图像项目」→「标准图像模型」。
2. 为每种卡片建一个类别（如：苹果 / 香蕉 / 小猫 / 铅笔…），每类拍 30–80 张不同角度、光线的照片。
3. 点「训练」→「导出」→ 选 **TensorFlow.js** →「下载我的模型」（压缩包内含 `model.json`、`metadata.json`、`weights.bin`）。
4. 解压，把这三个文件一起放进本项目的 `vendor/tm-model/` 目录。
5. 刷新页面进「物品识别」——会**优先用你的模型**，识别结果就是你训练的类别名（认你的卡片，准）。
> 运行时已本地化到 `vendor/tm/`（TensorFlow.js 3.21.0 + tm-image 0.8.5，断网也能跑）；未放置自定义模型时自动用通用 EfficientNet 兜底；自定义模型损坏 / 缺文件时也会自动回退通用模型，不会让「物品识别」报错。

---

## 九、后续迭代
- 增加更多手势（点赞、比心）与多人同屏对战
- 物品模式加「卡片收集图鉴」增强成就感
- 人脸打卡升级为「今日打卡排行榜」纯内存榜单（仍不存储）
- 接入 PWA，支持「添加到主屏」与完全离线缓存
- 增加投屏模式：主屏演示 + 副屏排队指引

> 版本：v0.4（猜拳赛制升级：局数设定 3/5/7/9/11/∞、赛点与结算横幅、出拳定格动画、电脑台词；模型加载超时放宽至 150s 并适配线上带宽；服务器开启 gzip）。构建日期：2026-10-23

---

## 十、服务器部署（自有 Nginx · 独立子域名）

> ✅ **已部署上线**：`https://caiquan.seaai.com.cn`（服务器 `106.53.105.40`，SSH 用户 `ubuntu`，网站根 `/var/www/caiquan`，Let's Encrypt 证书已申请并配自动续期 + 续期后自动 reload nginx）。

已按子域名 `https://caiquan.seaai.com.cn`（猜拳 AI 展台）配置，部署在网站**根路径**，比二级路径更干净。

> 摄像头与浏览器端 AI **强制要求 HTTPS 或 localhost**（与 `file://` 双击打不开是同一套浏览器安全规则），所以服务器必须配证书。

**零代码改动**：本项目所有资源均为相对路径，MediaPipe 的模型/wasm 用 `import.meta.url` 相对解析，根路径部署天然兼容，无需修改任何源码。

### 部署前准备（3 件事）
1. **DNS**：把 `caiquan.seaai.com.cn` 的 A 记录指向服务器 `106.53.105.40`（已生效）。
2. **证书**：`nginx-exhibit.conf` 默认用 Let's Encrypt 路径 `/etc/letsencrypt/live/caiquan.seaai.com.cn/`（已通过 `certbot certonly --webroot` 申请成功，续期由 certbot 定时任务 + `renewal-hooks/deploy/reload-nginx.sh` 自动 reload 保障）。
   - 重新签发/换证书：`certbot --nginx -d caiquan.seaai.com.cn` 或改 `ssl_certificate` 为通配证书路径。
3. **目录**：网站根 `/var/www/caiquan`（与 `deploy.sh` 的 `REMOTE_DIR` 对应）。

### 重新部署（改版后更新）
服务器 SSH 用 `ubuntu`（root 密码登录已禁用，ubuntu 有免密 sudo）：
```bash
# 在能 SSH 上 106.53.105.40 的机器上（确认 deploy/deploy.sh 顶部 SERVER=ubuntu@...、REMOTE_DIR=/var/www/caiquan）
bash deploy/deploy.sh
```
> 注：`deploy.sh` 用 `--rsync-path="sudo rsync"` 让远程以 root 写 `/var/www`；若你的 rsync 环境不支持批量大文件传输，可改为对 `vendor/` 下大模型逐个 `scp` 到 `/tmp` 再 `sudo mv` 归位、`chown -R www-data:www-data`。

> 想改用二级路径（如 `seaai.com.cn/caiquan`）？`deploy/nginx-exhibit.conf` 末尾附带了对应的 `location` 写法，照注释切换即可。

### 排错
- **MediaPipe 加载 wasm 失败**：多半是 nginx 不认识 `.wasm`。确认 `/etc/nginx/mime.types` 含 `application/wasm wasm;`（脚本已自动补齐，老版本缺失时手动加一行）。
- **nginx 起不来 / -t 报错**：优先检查证书路径是否存在；脚本在证书缺失时会跳过 reload 并提示。
- **页面能开但摄像头不可用**：地址栏必须是 `https://`（不是 http、不是 file://）。
- **改版后页面没更新**：模型/JS/CSS 缓存 30 天，强刷（Cmd+Shift+R）或改资源文件名；`index.html` 已设 `no-cache`。


