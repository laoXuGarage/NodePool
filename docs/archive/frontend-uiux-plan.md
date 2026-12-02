# NodePool 前端 UI/UX 改版方案与决策记录

> **历史资料，不再作为当前项目的功能或开发依据。** 本文记录 v1.018 至 v1.019 的方案调研、技术选型、分期与实施过程；其中的备选路线、待办事项、预期文件和验收计划只用于历史追溯。当前功能与界面以 `main` 分支代码及根目录 README 为准。
>
> v1.019 落地记录见 [`frontend-uiux-v1.019.md`](../frontend-uiux-v1.019.md)，v1.020 修正记录见 [`frontend-uiux-v1.020.md`](./frontend-uiux-v1.020.md)。归档时间：2026-12-02。
>
> 原始基线：仓库 `laoXuGarage/NodePool` 当时 `main`（commit `d18d532`，v1.018）的只读分析。按当时版本策略，发布时 `backend/config.py` 的 `VERSION` 标识由 `v1.018` 递增为 `v1.019`；这是该次改版的后端版本标识变更，不包含其他功能或运行参数调整。

## 0. 一句话结论

在**完全不碰 `backend/`、不改任何接口/设置/参数**的前提下，把现有 Apple 风浅色控制台升级为「现代数据控制台」：统一设计 token、重做曲线图（平滑 / 渐变 / 可交互）、重做表格皮肤、补齐三态与暗色，所有数据 100% 来自现有接口字段。

---

## 1. 现状盘点

| 项 | 现状 |
|---|---|
| 技术栈 | Vue 3.5 + Vite 5 + vue-router 4 + Element Plus 2.8（`package.json` 无任何图表库） |
| 样式 | `styles.css` 1212 行全局 + 各 view 的 `<style scoped>`；Apple 浅色（`#f5f5f7` / `#0071e3` / 大圆角 / 毛玻璃） |
| 页面 | 7 个：登录、仪表盘、机场管理、缓存池、节点标签、订阅输出、系统设置 |
| 图表 | 全部手写，**只在仪表盘**：① 评分走势 SVG 折线 ② 近期趋势 CSS 并列柱 |
| 表格 | 共 13 处 `el-table`（仪表盘 4 / 机场管理 3 / 缓存池 3 / 节点标签 3），视觉集中在 `styles.css:402-433` |
| 移动端 | 已有 `np-mobile-card` 卡片降级、底部胶囊导航（结构可沿用） |
| 暗色模式 | **无**（全仓无 dark / prefers-color-scheme 相关代码） |

### 现有图表实现细节

- **评分走势**：固定 `viewBox="0 0 720 180"` 拉伸铺满容器；直角折线 `L` 连接；13 色按最新评分排名硬分配；末端文字标签直接压在线旁做纵向避让；无图例、无 tooltip、无面积、无动画、无时间范围切换。
- **近期趋势**：三根 CSS 并列柱（`height: X%`），颜色 `#cbd5e1 / #4682B4 / #10B981`；无网格、无坐标轴、无时间刻度、无 hover 数值。
- **样式债务**：`styles.css` 第 ~724 行起还留着整套**旧版仪表盘**样式（`np-batch-gauge` 环形仪表、`np-pool-stack` 堆叠柱、`np-trend-range` 时间切换、`np-dash-layout` 等），在 `views/` 中**引用数为 0**，属于死代码（约 400+ 行）。

### 可复用数据（全部只读，无需新增字段）

| 接口 | 字段 | 用途 |
|---|---|---|
| `GET /api/dashboard` | `nodes_total / nodes_available / nodes_qualified / nodes_unavailable` | 顶部指标卡 |
| 同上 | `score_trend = { airports[], points:[{ts, scores:{id: 分数}}] }` | 评分走势折线 |
| 同上 | `share_history[] = { ts, total_nodes, total_available, total_published }` | 近期趋势 / 卡片迷你趋势 |
| 同上 | `airports[].score.{total, dimensions, suggestion, active_days}`, `speed_status` | 评分表 / 行内评分条 |
| 同上 | `groups[], runtime, logs` | 标签 chips / 检测进度 / 日志表 |
| `GET /api/dashboard?days=1\|7\|30` | 已有参数 | 时间范围切换（详见 5.1 说明） |
| `GET /api/logs?limit=100` | `ts, level, source, message` | 系统日志表 |
| `GET /api/nodes`, `/api/airports`, `/api/groups`, `/api/subscription`, `/api/settings`, `/api/speed/*` | 现有字段 | 各页表格与筛选（逻辑不动） |

> 轮询频率 8s、`api.js` 的请求路径与错误文案，均保持不变。

---

## 2. 现状问题清单（有代码依据）

**曲线图**

1. 固定 viewBox 被拉伸 → 宽屏下线条与文字水平变形，视觉发虚。
2. 直角折线 + 13 条硬色线 → 廉价感、糊成一团；末端文字标签互相挤压，且**没有图例**，无法关掉某条线。
3. 无 hover / 十字准星 / tooltip → 只能"看趋势"，不能"读数"。
4. 柱状图无网格、无坐标轴、无时间标签、无动画；颜色是随手指定的非语义色。
5. 无加载 / 空 / 错误态；`score_trend` 为空时只有一行灰字。
6. 网格线 `#eef2f7` 等硬编码浅色 → 深色环境不可读，也没有暗色方案。
7. 图表无 `role="img"` / `aria-label`，键盘用户无法获取信息。

**表格**

8. 表头 / 行高 / 对齐不统一，数值列未等宽右对齐，数字跳动。
9. 评分、流量、通过率、下载速度只会"裸显示"，缺少行内可视化（微条 / 色阶）。
10. 无粘性表头、无骨架屏、无统一空状态与错误重试。
11. `el-tag` 尺寸 / 圆角 / 语义色不统一，部分页面 `effect="plain"` 与全局样式冲突。
12. 移动端卡片降级信息密度偏低，与桌面视觉语言不一致。

**全局**

13. 浅色值（`#fff`、`#f5f5f7`）散落硬编码，无法接入主题切换。
14. 约 400+ 行死 CSS，维护负担。
15. 除 `v-loading` 外缺少 error / empty 的完整三态。

---

## 3. 红线（严格遵守，逐条可核对）

- ❌ 不修改 `backend/` 下任何文件（routes / db / config / schemas / scheduler / publish / detect / speed …）。
- ❌ 不新增、删除、重命名任何接口；不改接口入参默认值与返回字段。
- ❌ 不新增后端设置项、环境变量、数据库字段；不改轮询频率（8s 保持）。
- ❌ 不改任何业务动作语义：检测 / 暂停 / 继续 / 停止 / 重建订阅 / 筛选 / 排序 / 分页 / 机场启停 / 过滤准入 / 备份恢复 … 只改呈现层。
- ❌ 不动 `Dockerfile`、`docker-compose.yml`、CI 工作流、`vite.config.js`、`main.js`、`api.js`。
- ❌ 前端依赖克制：除 `package.json` 新增 `echarts` 一个运行时依赖（路线 B 已定）外，不引入任何其它包；不改动任何后端参数与配置。
- ✅ 主题、表格密度等纯前端偏好只存 `localStorage`，**不写入后端设置**。

---

## 4. 设计方向

> 注：本节为初版设计方向；最终视觉基调以第 10 节「精致动效版」为准（深墨绿 + 芥末黄），token 体系与三层结构沿用。

**「Apple 秩序感 × 现代数据控制台」**：保留现有干净的浅底、大圆角与毛玻璃，但把"所有卡片都一样白"改成清晰的 **底 → 卡 → 悬浮** 三层；信息密度提高，呼吸感保留；颜色全部语义化。

- **设计 token 化**：`--np-surface-1/2/3`、`--np-text-1/2/3`、`--np-chart-1..6`、`--np-status-{ok,warn,danger,info}`、`--np-radius-*`、`--np-space-*`、`--np-shadow-*`。Element Plus 变量一并接入。
- **主色**仍 `#0071E3`；图表改用一组协调色阶（蓝 / 青 / 紫 / 琥珀 / 绿 / 玫红），按排名稳定分配，避免"红黄绿=差"的语义误读。
- **数字**统一 `tabular-nums`，标题字重 / 字距 / 行高统一。
- **动效**只做 150–250ms 克制的过渡（描边入场、hover 高亮、tooltip 淡入），`prefers-reduced-motion` 降级。
- **暗色模式（可选）**：CSS 变量覆盖 + 图表色适配 + Element Plus 暗色变量，默认跟随系统，可手动切换并记忆。

---

## 5. 改造明细

### 5.1 曲线图（核心）

新增 `src/components/charts/` 三个纯前端组件：

| 组件 | 能力 |
|---|---|
| `NpLineChart.vue` | 响应式 SVG（`viewBox` + `preserveAspectRatio` / `ResizeObserver`）、Catmull-Rom → 三次贝塞尔**平滑曲线**、线性渐变**面积填充**、**十字准星 + tooltip**（显示时间与各机场分数）、**可点击图例筛选**、末端数值徽标、描边入场动画、空 / 加载 / 错误三态、`role="img"` + `aria-label` |
| `NpBarChart.vue` | 近期趋势改为圆角柱 / 堆叠面积（三系列：`total_nodes` / `total_available` / `total_published`），带网格、时间轴、hover tooltip、图例 |
| `NpSparkline.vue` | 4 个指标卡内嵌迷你趋势，数据取 `share_history`，纯展示不新增请求 |

配套规则：

- **线条收敛**：Top 5 高辨识色 + 其余折叠为「其他机场」（可展开），解决 13 线糊成一团；配色与排名解耦，避免 today 的颜色和昨天对不上。
- **时间范围**：复用**已有**的 `/api/dashboard?days=7|30` 参数（不改后端）。注意后端 `share_history(max(days, 7))` 会把 1 天强制成 7 天，因此「近 1 天」视图由**前端对已有数据做切片**实现，并在 UI 上如实标注，不改后端一行代码。
- **主题适配**：网格线、坐标轴文字、面积渐变、tooltip 全部走 CSS 变量，浅 / 深两套自动生效。

### 5.2 表格（核心）

**不换库**，继续用 `el-table`，只加一层 `np-table` 视觉规范（全局 CSS + 少量 scoped）：

- 统一表头（11px / 字距 / 细分隔线）、行高 44px、hover 柔和高亮、**粘性表头**、圆角容器。
- 数值列右对齐 + `tabular-nums`；评分 / 流量 / 通过率 / 下载速度加**行内微型条 + 语义色阶**（全部用现有字段：`score.total`、`node_count`、流量字段、`passed`）。
- 状态 pill 统一尺寸 / 圆角 / 语义色，消除 `effect="plain"` 与全局样式的冲突。
- 工具栏保留现有搜索 / 筛选 / 分页逻辑，仅重排为「搜索 + 筛选胶囊 + 密度切换 + 结果计数」；密度偏好存 `localStorage`。
- **三态补齐**：骨架屏（loading）、统一空状态组件（含引导文案）、错误重试卡片（沿用 `api.js` 现有错误文案）。
- 移动端沿用 `np-mobile-card` 并升级：信息分组、色阶评分条、状态 pill。

覆盖范围：仪表盘（机场评分表 + 日志表）、机场管理（3 表）、缓存池（3 表）、节点标签（3 表）。

### 5.3 全局与页面

- 仪表盘顶部 4 个指标卡 → 「数值 + 环比 + 迷你趋势 + 语义色」，数据仍来自 `nodes_total / nodes_available / nodes_qualified / nodes_unavailable` 与 `share_history`。
- 检测进度保留 `el-progress` 逻辑与 8s 轮询；视觉可做分段 / 环形（死代码里的 `np-batch-gauge` 可复活，纯前端）。
- 侧栏、移动顶部条 / 胶囊导航：只对齐新 token，结构不变。
- a11y：图表 `aria-label`、表格 `caption`、tooltip 键盘可达、focus ring。
- **P2 可选**：清理 `styles.css` 中 0 引用的旧仪表盘样式（约 400 行），纯删除不影响功能。

---

## 6. 技术路线（已定：B · ECharts）

> 用户已确认选择 **B**，并明确「前期先出效果图，后期细节再调整」。本节按 B 定稿，A 仅留作对照。

| | A. 零新增依赖（未采用） | **B. 引入 ECharts（采用）** |
|---|---|---|
| 做法 | 纯 Vue SFC + SVG / CSS | `echarts/core` 按需注册 |
| `package.json` | 不变 | 新增 `echarts` 一个运行时依赖 |
| Docker / CI | 完全不变 | 需重装依赖，`npm ci` 多拉一个包，构建产物增大 |
| 交互上限 | hover / 图例 / 范围切换 | 额外有 axisPointer 十字准星、legend 原生筛选、dataZoom、导出图片、多图联动 |
| 风险 | 最低 | 中等，换来交互与后续扩展空间 |

**按 B 落地的约束**

1. 只装 `echarts` 一个包，不引入 `vue-echarts` 之类的二次封装，避免版本耦合。
2. 生产按需引入，不全量 `import * as echarts`：

```js
// frontend/src/components/charts/echarts-setup.js
import * as echarts from 'echarts/core'
import { LineChart, BarChart, PieChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, GraphicComponent, DataZoomComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
echarts.use([LineChart, BarChart, PieChart, GridComponent, TooltipComponent,
  LegendComponent, GraphicComponent, DataZoomComponent, CanvasRenderer])
export default echarts
```

3. 统一封装 `NpChart.vue`：内部完成 `init / setOption / ResizeObserver / dispose`，对外只暴露 `option` 与 `theme`；主题切换用 `setOption(option, true)` 重绘，不 dispose 重建实例。
4. 依赖只影响前端构建链；`backend/**`、`api.js`、8s 轮询、请求路径 / 入参 / 频率**全部不变**。
5. 体积兜底：优先靠按需注册裁剪；`vite.config.js` 属红线不动清单，若确实需要单独分包，须先向用户确认后再动。

---

## 7. 预期改动文件

**新增**（全部前端）

```
frontend/src/components/charts/echarts-setup.js   # B 新增：按需注册
frontend/src/components/charts/NpChart.vue        # B 新增：实例生命周期封装
frontend/src/components/charts/NpLineChart.vue    # 产出 line option
frontend/src/components/charts/NpBarChart.vue     # 产出 bar option
frontend/src/components/charts/NpRingChart.vue    # 产出 pie/doughnut option
frontend/src/components/charts/NpSparkline.vue
frontend/src/components/NpStatCard.vue
frontend/src/components/NpEmptyState.vue
frontend/src/components/NpThemeToggle.vue          # 后期（深色模式待定）
frontend/src/styles/tokens.css                    # 可选：token 从 styles.css 拆出
```

**修改**

```
frontend/src/styles.css                        # token 层 / 表格层 / 暗色 / 死代码清理
frontend/src/views/Dashboard.vue                # 图表替换 + 指标卡 + 检测卡
frontend/src/views/{Airports,Nodes,Groups}.vue  # 仅类名、三态、行内可视化，不动业务逻辑
frontend/src/App.vue                          # 主题挂载（可选）
frontend/index.html                            # theme-color（可选）
```

**保持不变**：`api.js`、`main.js`、`backend/**`、`Dockerfile`、`docker-compose.yml`、`.github/workflows/**`，以及所有接口路径 / 入参 / 返回字段 / 8s 轮询。

**B 特有变更**：仅 `package.json` 新增 `echarts` 依赖；`vite.config.js` 保持不动。

---

## 8. 分期与验收

| 阶段 | 内容 | 产出 |
|---|---|---|
| **前期（本轮，已完成）** | 技术路线 B 的可运行效果图，确认视觉与图表形态 | `NodePool-UIUX-效果图-ECharts版.html` |
| **P0** | 设计 token + `NpChart` 封装 + 仪表盘三类图表落地 | 仪表盘焕新，收益最大 |
| **P1（后期细节）** | 13 处表格皮肤 / 其余页面 / 移动端卡片 / 三态 / 深色模式 | 全站一致 |
| **P2（后期细节）** | 死 CSS 清理、a11y、动效克制化与性能打磨 | 工程整洁度 |

**验收标准**

1. `npm run build` 通过；运行时依赖仅新增 `echarts` 一个，不得引入其它包。
2. 浏览器 Network 对比：所有请求**路径 / 参数 / 频率与改版前完全一致**（8s 轮询不变）——B 路线同样适用，图表库只在前端渲染，不产生新请求。
3. 7 个页面功能回归：增删改查、检测控制、筛选排序分页、订阅重建、备份恢复等交互行为不变。
4. 375 / 768 / 1440 三档宽度无横向溢出、无遮挡；深色模式若纳入，浅 / 深两主题都要过。
5. 图表空数据 / 加载中 / 请求失败三态均有明确呈现；控制台无报错。
6. `echarts` 实例随组件卸载 `dispose`，ResizeObserver 正确解绑，无内存泄漏；主题切换不重建实例。

---

## 9. 决策状态

| 项 | 状态 | 结论 |
|---|---|---|
| 技术路线 | ✅ 已定 | **B · ECharts**（用户确认） |
| 视觉基调 | ✅ 已定 | 参考图「精致动效版」：深墨绿 + 芥末黄 + 大圆角浮起卡片 |
| 深色模式 | ⏳ 后期再定 | 效果图中已给「暗色预览」按钮验证观感；是否正式纳入、默认跟随系统还是仅手动，留到 P1 |
| 动效强度 | ⏳ 后期再调 | 当前偏饱满，正式实现时按「细节后期调整」收敛时长与幅度 |

> 用户明确：**前期先把效果做出来，细节后期再调整**。因此本轮只交付 B 路线的可运行效果图，不改动项目代码；表格皮肤、深色模式、三态、全站铺开归入后期。

> 所有效果图里的数字均为**演示用假数据**，正式实现时全部渲染真实接口数据；效果图展示的是版式与视觉语言，不代表新增了任何字段或指标。

---

## 10. 视觉基调补充：精致动效版（参考图）

用户补充的参考图为「深墨绿侧栏 + 芥末黄点缀 + 大圆角浮起白卡 + 有机背景形状 + 细线图表 / 平滑波浪曲线 / 环形图 + hover 浮标」的插画式 dashboard。结论：**可以做，且不需要动任何后台字段**。

### 风格 token

| 角色 | 值 |
|---|---|
| 主色（深墨绿） | `#2f4a47` — 侧栏、深色指标卡、主图表线 |
| 强调（芥末黄） | `#e3a51b` — 主指标卡、次要曲线、环图分段、状态点 |
| 辅助（青蓝） | `#1c9faa` — 环图第三段 |
| 底色 / 卡片 | `#e9f1f3` / `#ffffff` |
| 形状 | 圆角 20–28px、柔和阴影 `0 12px 34px rgba(31,66,70,.09)`、hover 上浮 -4px |
| 背景装饰 | 左上黄色大圆 + 右下浅色大圆 + 细线环，缓慢浮动 + 鼠标视差 |

### 动效清单（已在效果图中实现）

1. 卡片 / 指标卡错峰入场（fade-up，60–540ms 阶梯）
2. 数字 count-up 滚动（1.15s easeOutCubic）
3. 曲线 `stroke-dashoffset` 描边绘制（1.55s，双线错峰）+ 渐变面积淡入
4. 环图三段依次描边（`pathLength` 精确匹配，180ms 错峰）
5. 细线柱逐根生长（`scaleY`，90ms 错峰）
6. 曲线 hover：十字准星 + 跟随圆点 + 浮标读数（默认在峰值处展示）
7. 卡片 hover 上浮、圆形箭头按钮旋转、侧栏菜单位移与白色胶囊激活态
8. 检测状态点呼吸脉冲
9. 背景有机形状浮动 + 鼠标视差
10. 「重播动效」按钮可重看全部入场动画
11. `prefers-reduced-motion` 全量降级

### 内容映射（不新增任何字段）

| 参考图元素 | NodePool 现有数据 |
|---|---|
| 顶部彩色指标卡 | `nodes_total` / `nodes_qualified` / `last_batch`（批次进度） |
| Last Trips 列表 | `logs` 或 `nodes` 的 `display_name` / `airport_name` / `last_tested_at` / `latency` |
| Statistics 细线柱 | `groups[].passed` |
| Flights Share 环图 | `nodes_qualified` / `nodes_available - nodes_qualified` / `nodes_unavailable`（互斥三段，合计 = `nodes_total`） |
| Flights Schedule 波浪线 | `score_trend.points[].scores`（两条机场评分线，同为 0–100 量纲） |

> 参考图中的飞机插画替换为「节点网络」抽象插画，避免语义错位；深色模式仍作为 P1 可选项，本版忠于参考图的浅色基调。

### 与既有方案的关系

本版只替换「视觉基调」（原第 9 节问题 3 的自定义答案），**红线、图表组件拆分、表格规范、分期验收全部不变**。该版效果图用原生 CSS / JS + 内联 SVG 实现，目的是先确认视觉；技术路线最终定为 **B（ECharts）**，第 11 节给出同视觉语言的真库版效果图，正式实现按 B 落地。

对应效果图：`NodePool-UIUX-效果图-精致动效版.html`（数字为演示假数据）。

---

## 11. 技术路线 B 效果图（本轮交付）

对应文件：`NodePool-UIUX-效果图-ECharts版.html`。与第 10 节**视觉语言完全一致**，区别是图表层由手写 SVG 换成**真实 ECharts 5.5.1 渲染**，用来验证 B 路线的效果上限。为保证单文件离线可预览，已把 `echarts.min.js`（约 1.03 MB）内联进 HTML；正式实现时改为 npm 依赖 + 按需引入，不会内联。

### B 带来的真实能力（效果图里可交互）

| 能力 | 效果图中位置 |
|---|---|
| `axisPointer: cross` 十字准星 + 自定义浮标读数 | 评分走势悬停 |
| `legend` 原生点击筛选系列 | 评分走势图例（点机场名隐藏 / 显示） |
| `dataZoom inside`（Shift + 滚轮缩放） | 评分走势 |
| `areaStyle` 线性渐变面积 + `smooth` 平滑曲线 | 评分走势五条线 |
| `showBackground` 背景轨道 + 圆角细柱 + 逐根生长 | 各分组通过数 |
| `graphic` 中心文字 + `emphasis.scale` 悬浮放大 + 分段错峰绘制 | 节点构成环图 |
| `setOption(option, true)` 主题重绘 | 右上「暗色预览」 |
| `prefers-reduced-motion` 降级 + 「重播动效」 | 全局 |

### 数据仍是零新增

效果图用演示假数据渲染，字段与第 10 节映射表完全一致：`score_trend` / `groups[].passed` / `nodes_total` / `nodes_qualified` / `logs` / `runtime`。ECharts 只消费前端已拿到的数据，不新增任何请求。

### 前后期边界（按用户要求）

- **前期（已做）**：B 路线效果图定样子 —— 视觉基调、三类图表形态、动效语言、主题预览。
- **后期（待动工）**：把效果图里的 `option` 搬进 `NpChart.vue` 并接真实接口；13 处表格皮肤、深色模式是否落地、空 / 加载 / 错误三态、移动端、a11y、死 CSS 清理、动效时长收敛。
- **红线不变**：不碰 `backend/**`，不增删改接口 / 入参 / 返回字段 / 后端设置 / 环境变量，不改 8s 轮询与任何业务动作语义。

---

## 12. P0 已实施（用户「开工」后落地）

技术路线 B 与视觉基调确认后，已在正式工作副本 `NodePool-src/`（基于 `main@d18d532`）完成 P0 仪表盘。**项目代码已真实修改**，详细清单见 `NodePool-P0-改动说明.md`。

### 实施要点

- `package.json` 只新增 `echarts` 一个依赖；`echarts-setup.js` 按需注册 Line/Bar/Pie 与 Grid/Tooltip/Legend/Graphic/DataZoom/CanvasRenderer。
- 新增 `NpChart.vue`（实例生命周期 + legend 筛选状态保持 + `replayKey` 重播）、`options.js`（4 个纯函数 option）、`NpCountUp.vue`（数字滚动）。
- `Dashboard.vue` 保留全部请求路径 / 参数 / 8s 双轮询 / 5 个业务动作 / 两张表格 / 日志筛选，仅替换图表层与呈现层，并补齐骨架 / 错误 / 空三态。
- `styles.css` **末尾追加**视觉基调层覆盖 `:root` 与侧栏，不改写任何原有规则；`App.vue` 未改（纯 CSS 覆盖即可）。
- 深色模式按「后期细节再调整」未启用，token 已抽离为 `--np2-*`。

### 验证结论

- `npm install` + `npm run build` 通过（2183 modules，0 error），产物输出到临时目录，未污染 `backend/static`。
- Node 侧 option smoke test 通过：4 个图表 option 正常、空数据守卫生效、null 评分点正确转 `null`。
- `git diff --name-only -- backend frontend/src/api.js frontend/src/main.js frontend/vite.config.js` 为空；Network 请求清单与改版前完全一致。
- Dashboard chunk 591 KB / gzip 199 KB（按需引入后的 ECharts）；`vite.config.js` 属红线未动，未做手动分包。

### 与本方案前 11 节的关系

第 1–11 节的现状分析、红线、设计 token、分期与验收标准**全部继续有效**；本节只记录 P0 的实际落地结果。P1 / P2 范围不变，见第 8 节与 `NodePool-P0-改动说明.md` 第七节。

---

## 13. 全站成品实施结果（用户授权「直接做、大改也行、不动后端」）

用户明确不再逐项确认，要求直接看到成品，允许大改前端，唯一红线是**不动后端**。因此把第 8 节里原计划的 P1 / P2 全站铺开一次性完成。

### 新增文件

| 文件 | 职责 |
|---|---|
| `frontend/src/theme.js` | 主题状态：浅色 / 深色 / 跟随系统，`localStorage` 持久化，`data-theme` 根节点属性，`isDark` 响应式 ref |
| `frontend/src/theme.css` | 全站皮肤层，最后引入：设计 token、浅/深双主题变量、Element Plus 全组件重皮、表格深度美化、页头/卡片/工具栏、壳层、动效、响应式、a11y |

### 改动文件

| 文件 | 改动 |
|---|---|
| `frontend/src/main.js` | 仅追加 `theme.js` / `theme.css` 两行 import，路由与 Element Plus 注册原样 |
| `frontend/src/App.vue` | 重做壳层：顶部玻璃栏、侧栏精修、路由过渡、移动端顶栏/底栏；保留 `checkAuth` / `logout` / `checkUpdate` / 折叠持久化 / `mq` / `afterEach` 全部原有逻辑与类名 |
| `frontend/src/views/Dashboard.vue` | `chartFlags.dark` 接 `isDark`，新增 `themeKey` 传给 4 个图表；其余业务逻辑零改动 |
| `frontend/src/components/charts/NpChart.vue` | 新增 `themeKey` prop 与 notMerge 主题重绘 watch |
| `frontend/src/views/Login.vue` | 重写视觉（墨绿 + 芥末黄、有机背景、入场动画、主题切换），`login()` 调用与表单逻辑不变 |
| `frontend/index.html` | `theme-color` 改为墨绿 |

### 视觉与交互清单

- 双主题 token：浅色 `#e9f1f3` 底 / 白卡；深色 `#0e1b1a` 底 / `#182825` 卡；强调色浅色墨绿、深色芥末黄，Element Plus 全套 CSS 变量同步覆盖。
- 表格：粘性毛玻璃表头、行 hover 金色左条、等宽数字、去斑马纹、精致空态、排序箭头与固定列适配；覆盖 13 处 `el-table`。
- 页面：恢复并精致化大标题（金色竖条）、描述行内代码 pill、工具栏胶囊化、卡片浮起 hover、状态 pill、统一 focus-visible 环与滚动条。
- 壳层：顶栏面包屑 + 运行状态脉冲 + 主题切换；侧栏深墨绿渐变 + 装饰圆 + 金色激活指示条 + 吸附；路由 `np-fade` 过渡。
- 深色兼容：Dashboard 局部变量 `--card/--text/--line/--soft` 覆盖、骨架屏压暗、Groups / Nodes scoped 硬编码白底统一压暗、ECharts option 深色配色（`options.js` 已有 `theme(dark)`）。
- 动效降级：`prefers-reduced-motion` 全局关闭动画与过渡。

### 红线与验证（与第 12 节同样适用）

- `backend/**`、`api.js`、`vite.config.js`、Dockerfile、CI **0 diff**；所有接口路径 / 入参 / 返回字段 / 8s 轮询 / 业务动作语义不变。
- 各页面 `<script setup>` 业务逻辑、表格列定义、表单与 CRUD 弹窗**未改**，只加一层 CSS 皮肤与壳层。
- `npm run build` 通过（2185 modules，0 error）；编译产物中深色选择器 33 处、scoped 深色规则编译正确。
- 预览链路逐接口验证 200：`/api/auth/me`、`/api/dashboard`、`/api/airports`、`/api/groups`、`/api/settings`、`/api/subscription`、`/api/speed/overview`、`/api/speed/nodes`、`/api/nodes`、`/api/logs`、`/api/system/update-check`（仅用于验证前端渲染，不改变任何线上接口）。

### 未纳入（可选后续）

- `styles.css` 约 400+ 行旧仪表盘死代码清理（不影响运行，留待单独整理）。
- `vite.config.js` 手动分包 ECharts / Element Plus（该文件属红线不动清单，需先确认再动）。
- 动效时长与幅度的进一步收敛（当前按参考图的饱满动效交付）。
