# 功能可用性审查（2026-11-20）

审查口径：**用户实际用的时候，能不能拿到承诺的结果**。不看代码风格，不猜需求。
证据等级：`实测`（真跑过）> `代码事实`（读代码可确定）> `推断`（需人工核实）。

## 结论

| 严重度 | 问题 | 用户感受 | 证据 |
|---|---|---|---|
| P0 | 学生点课件名 → 打开是 401 未授权 | 「老师传的讲义打不开」 | 实测 401 |
| P0 | 灵感卡「下载参考素材」→ 401 | 「素材下载失败」 | 实测 401 |
| P0 | 生成能力依赖供应商配置，未配即不可用 | 「点生成没反应/提示找老师」 | 实测提示 |
| P1 | 课程审核可被绕过，空课程直接「通过」 | 管理员误操作直接放出空课 | 实测 200 |
| P1 | 批注漏传字段时静默清空已有批注 | 老师写的话消失，学生看不到 | 实测 |
| P1 | 13 处失败静默吞掉（学习记录、项目列表等） | 「明明完成了，进度还是 0」 | 代码事实 |
| P1 | 学生账号只能批量生成，无法单个添加或转班 | 「转来一个学生，加不进班」 | 代码事实 |

接口层是干净的：前端调用的 **126 条路径全部能在后端找到**，没有死链。问题都出在「调得到但用不成」。

---

## 一、P0：用户走不到结果

### 1. 学生端课件下载必然 401

`apps/web/app/courses/page.tsx:98` 把课件地址直接放进 `<a href target="_blank">`：

```tsx
<a href={courseMaterialDownloadUrl(material.materialId)} target="_blank" rel="noreferrer">
```

后端该端点只认 `Authorization: Bearer`（`apps/api/app/courses` 的 materials 路由），浏览器点链接不会带这个头。

实测（materialId=`fhbjrbIvn0jiKzBt`）：

| 请求方式 | 结果 |
|---|---|
| 无凭证（等价学生点链接） | **401** |
| 带 Bearer | 200 |

**同一份代码里已经有正确做法**：`api-client.ts:752` 的注释写着「直接塞进 `<a href>` 必然 401，所以必须自己取 blob 再存盘」，后台课件页（`admin/courses/page.tsx:218`）走的就是 `downloadCourseMaterial()`。学生端漏了。

修法：学生课程页改用 `downloadCourseMaterial(session.accessToken, ...)`。

### 2. 灵感卡参考素材下载同样 401

`apps/web/app/inspiration/page.tsx:37` 同样用裸链接：

```tsx
<a href={inspirationAttachmentUrl(item.caseId)}>下载参考素材</a>
```

后端 `GET /inspiration/{case_id}/attachment` 依赖 `session_dependency`。实测无凭证访问返回 **401**。

修法同上，抽一个 blob 下载函数复用。

### 3. 生成能力是「配置态功能」

学生点「发送并生成」时，前端会在提交前检查模型可用性，不可用则不发请求、直接提示：

> 老师还没有开启可用的网页创作模型。

提示本身是好的（实测，不崩、不报错、责任指向清晰）。但含义是：**模型没配好，学生一个作品都做不出来**。

已确认需人工核实的一项：线上（`shaoer.seaai.com.cn`）当前只配置了 `deepseek-chat`（文本）与 `doubao-seedream`（图片），视频与音乐供应商为空。若属实，则「视频创作」「音乐创作」两个入口对学生是**永久不可用**状态。

---

## 二、P1：能走通，但结果不对

### 4. 课程审核状态机可绕过

`apps/api/app/courses/routes.py`：

| 动作 | 校验 | 实测 |
|---|---|---|
| `POST /courses/{id}/submit-review` | 检查标题与课时内容，空课程被拒 | 422 `course needs title and lesson content before review` |
| `POST /courses/{id}/review/approve` | **无任何校验**，直接 `review_status="approved"` | 200 |

后果：管理员可以对一门**从未送审、内容为空**的草稿直接点「通过」，然后发布到班级。实测空课程成功发布，学生端能看到一张只有标题的课程卡。

修法：`approve` 校验当前状态必须为 `pending_review`，且内容非空。

### 5. 批注接口漏字段会静默清空已有批注

接口 `POST /learning/submissions/{id}/annotate` 的 `feedback` 有默认值 `""`，且 Pydantic 默认忽略未知字段。

实测：

| 请求 | 返回 | 库里的 teacherFeedback |
|---|---|---|
| `{"feedback":"做得不错","status":"reviewed"}` | 200 | 正确写入 |
| `{"note":"错误字段名"}` | **200** | **被清空成 `""`** |

即：字段名写错、或调用方漏传，都会「成功返回 + 悄悄删掉老师的批注」。学生再也看不到。

修法：`feedback` 设为必填；请求模型加 `extra="forbid"`，字段错时直接 422。

### 6. 失败被静默吞掉（13 处）

统计口径：`catch(() => undefined)` / `catch(() => {})`，共 13 处。影响用户的几处：

| 位置 | 吞掉的是什么 | 后果 |
|---|---|---|
| `app/courses/page.tsx:74,87` | 学习事件上报（完成课时、交作业） | 学生完成课程但后台统计不到 |
| `app/workspace/html/page.tsx:95` | 我的项目列表 | 加载失败显示空列表，看起来像「项目丢了」 |
| `app/components/creative-workspace.tsx:216,232` | 学分余额 | 余额显示为空，不提示原因 |
| `app/works/[id]/page.tsx:93` | 点赞/收藏/评论数 | 互动数一直是 0 |

修法：至少给一个可读的降级提示（toast 或行内文案），不要静默。

### 7. 学生只能「批量生成」，不能单个加人 / 转班

后端 `POST /organizations/{id}/students` **不存在**（只有 GET），唯一入口是 `/students/batch`（按前缀生成 N 个）。班级成员也没有「加入/移出」端点：`/classrooms/{id}/students` 只有 GET。

后台「课堂与排课」页的按钮只有「成员与任教」「开课/暂停/结课」「分配老师」。

用户场景缺口：插班生、转班、单个补建账号，全部做不了；只能再跑一次批量生成，或用班级之外的账号。

### 8. `/courses` 水合不一致

学生课程页控制台报 `Minified React error #418`（服务端与客户端文本不一致）。页面能显示，但水合失败会让首次交互偶发失效。属推测范围：具体触发点需在 dev 下复现定位（`React #418` = text content mismatch）。

---

## 三、P2：边角

- **未知字段静默忽略**：所有请求模型都是 Pydantic 默认行为。前端字段改名时会「成功但不生效」，第 5 条就是实例。建议关键写接口加 `extra="forbid"`。
- **错误文案透英文**：班级不存在时发布返回 `{"detail":"classroom not found"}`，前端直接展示。
- **学生端单个作业无回填**：批注后老师侧需刷新才看到「已有批注」，无乐观更新。
- **`/works` 是死路由**：`app/works/` 下只有 `[id]` 和 `examples`，直接访问 `/works` 404；`student-access-gate.tsx:13` 的 `PROTECTED_ROUTES` 里仍列着它（陈旧配置，无实际影响）。

---

## 四、已验证正常（别乱改）

| 项 | 结论 | 方式 |
|---|---|---|
| 前后端契约 | 前端 126 条路径全部命中后端 181 条路由 | 脚本对账 |
| 后台 10 个页面 | 全部正常渲染，控制台 0 错误 | Playwright 真机 |
| 管理员登录 | 正常，落地 `/admin` | 实测 |
| 建老师、批量建学生、建课程、建班级 | 全部 200，数据可回读 | 实测 |
| 发布课程到班级 → 学生可见 | 闭环通 | 实测 |
| 学生提交作业 → 老师批注 → 学生看到批注 | 闭环通（字段正确时） | 实测 |
| 学习进度写入 | `PUT /learning/progress/{id}` 正常落库 | 实测 |
| 无模型时的创作 | 前端拦截并给中文提示，不发无效请求 | 实测 |
| 学生端 7 个主页面 | 正常渲染（除 `/courses` 水合告警） | Playwright 真机 |
| 生产构建 | 42 页静态生成通过 | `next build` |

---

## 五、本轮已修

**后台「同路径改 query」的 tab 联动失效**——上一轮把原生 `<a>` 换成 `next/link` 后，页面不再整页刷新，而 5 个后台页面只在挂载时读一次 `window.location.search`，导致「去编辑这件作品资料」「查看额度」这类跳转点了没反应。

修法：新增 `app/admin/components/use-query-tab.ts`（订阅 `useSearchParams`），5 个页面改用它，并在参数消失时回落到默认 tab；`admin/layout.tsx` 加 Suspense 边界。

复测（Playwright，真登录）：

| 操作 | 结果 |
|---|---|
| 点「查看额度」 | tab 切到「额度与积分」✅ |
| `/admin/users?tab=batch` | 「批量创建」✅ |
| 从 `?tab=batch` 点侧栏回干净 URL | 回到「账号目录」✅ |
| `/admin/showcase?tab=import` | 「批量导入」✅ |

`tsc` 干净，前端 182 测试全过，生产构建通过。

---

## 六、建议修复顺序

1. 课件 + 素材下载改 blob（两处，半天内可完成，用户立刻可用）
2. 审核 `approve` 加状态与内容校验（防误放出空课）
3. 批注接口 `feedback` 必填 + `extra="forbid"`（防数据丢失）
4. 静默吞错加降级提示（学习记录优先）
5. 单个加学生 / 转班（需要产品口径确认再动）
6. 视频/音乐供应商补齐（属运营，不是代码）
