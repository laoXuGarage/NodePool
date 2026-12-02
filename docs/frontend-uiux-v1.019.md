# NodePool v1.019 — 前端 UI/UX 全站改版

> **文档状态：部分仍有效。** ECharts 按需引入、图表组件封装和双主题等内容仍具有实现背景与维护参考价值；版本改动清单、构建数据、旧升级命令及可选后续只用于历史追溯。v1.020 至 v1.028 已继续调整界面，当前实现以 `main` 分支代码及根目录 README 为准。

发布日期：2026-12-01
对应提交：`v1.019`

本版本只重做前端呈现层：视觉语言、图表、表格、壳层、登录页与深色模式。后端业务逻辑、接口与运行参数一律不动。完整方案与决策记录见 [`frontend-uiux-plan.md`](./archive/frontend-uiux-plan.md)。

## 视觉基调

沿用参考图的「精致动效 dashboard」语言：深墨绿侧栏、芥末黄强调、浅蓝灰底、大圆角浮起白卡、有机背景装饰、细线图表与平滑曲线。

| Token | 浅色 | 深色 |
|---|---|---|
| 背景 | `#e9f1f3` | `#0e1b1a` |
| 卡片 | 白 / 玻璃 | `#182825` |
| 强调 | 墨绿 `#2f4a47` | 芥末黄 `#e9b32c` |

设计变量集中在 `frontend/src/theme.css` 的 `--np2-*`，浅/深两套由 `:root[data-theme="dark"]` 覆盖，Element Plus 的 CSS 变量同步重映射。

## 图表：改用 ECharts

- `frontend/package.json` 新增 **`echarts ^5.5.1` 一个依赖**，无其它新增包、无 `vue-echarts` 等二次封装。
- `echarts-setup.js` 用 `echarts/core` 按需注册 Line / Bar / Pie + Grid / Tooltip / Legend / Graphic / DataZoom + CanvasRenderer。
- `NpChart.vue` 统一封装 `init / setOption / ResizeObserver / dispose`；轮询用 merge 平滑刷新并保留用户点击图例的筛选状态，主题切换用 `setOption(option, true)` 重绘，不重建实例。
- `options.js` 产出四类 option：评分走势（平滑曲线 + 渐变面积 + 十字准星 + 图例筛选 + Shift 滚轮缩放）、节点构成环图、分组通过细柱、近期趋势三系列柱；均带空数据守卫。
- 数据全部来自现有 `/api/dashboard`、`/api/logs?limit=100`，**不新增任何字段或请求**。

## 改动清单

**新增**

```
frontend/src/theme.js                        主题状态（跟随系统 / 手动 / localStorage）
frontend/src/theme.css                       全站皮肤层：token / 双主题 / 表格 / 组件 / 动效 / 响应式
frontend/src/components/charts/echarts-setup.js
frontend/src/components/charts/NpChart.vue
frontend/src/components/charts/NpCountUp.vue
frontend/src/components/charts/options.js
docs/frontend-uiux-plan.md                    方案与决策记录
docs/frontend-uiux-v1.019.md                  本文件
```

**修改**

| 文件 | 改动 |
|---|---|
| `frontend/src/views/Dashboard.vue` | 手写 SVG/CSS 图表换成 ECharts，重排视觉，补齐骨架 / 错误 / 空三态与动效；5 个业务按钮、8s 双轮询、两张表格、日志筛选原样保留 |
| `frontend/src/App.vue` | 顶部玻璃栏（面包屑 / 运行状态 / 主题切换 / GitHub / 版本）、侧栏精修、路由过渡、移动端顶栏与底部导航；`checkAuth` / `logout` / `checkUpdate` / 折叠持久化等原有逻辑不变 |
| `frontend/src/views/Login.vue` | 墨绿 + 芥末黄视觉重写，`login()` 与表单逻辑不变 |
| `frontend/src/styles.css` | 末尾追加视觉基调层，未改写任何原有规则 |
| `frontend/src/main.js` | 仅追加 `theme.js` / `theme.css` 两行 import |
| `frontend/index.html` | `theme-color` 改为墨绿 |
| `frontend/package.json` / `package-lock.json` | 新增 `echarts` 依赖 |
| `backend/config.py` | **`VERSION` 由 `v1.018` 递增为 `v1.019`**（仓库既有版本策略；仅版本标识字符串，不含任何功能或参数改动） |

## 全站皮肤

- 13 处 `el-table`：粘性毛玻璃表头、去斑马纹、行 hover 金色左条、数字等宽右对齐、精致空态、排序与固定列适配。
- 按钮 / 输入 / 标签 / 弹窗 / 分页 / 消息 / 加载：统一跟随双主题。
- 页头大标题、工具栏胶囊、卡片浮起 hover、状态 pill、focus-visible 环、滚动条。
- 深色模式：默认跟随系统，顶栏与登录页可手动切换，选择持久化；ECharts 按深色配色重绘。
- 动效：卡片错峰入场、数字滚动、图表描边与生长、hover 位移、背景视差；`prefers-reduced-motion` 全局降级。

## 红线（逐条可核对）

- `backend/**` 除 `config.py` 的 `VERSION` 字符串外 **0 diff**；无任何业务功能、参数、接口、设置改动。
- 所有接口路径 / 入参 / 返回字段 / 8s 轮询 / 业务动作语义不变；Network 请求清单与改版前完全一致。
- `frontend/src/api.js`、`vite.config.js`、`Dockerfile`、`docker-compose.yml`、CI 工作流 0 diff。
- 各页面 `<script setup>` 业务逻辑、表格列定义、表单与 CRUD 弹窗未改。

## 构建与验证

```bash
cd frontend
npm ci
npm run build          # 输出到 ../backend/static（与 Dockerfile 一致）
```

- `npm run build` 通过：2185 modules，0 error。
- 编译产物中深色选择器、scoped 深色规则校验正确，CSS 括号平衡。
- 预览链路 11 个接口逐项验证可用。
- 图表 option 做过 Node 侧 smoke test：四类 option 正常、空数据守卫生效、null 评分点正确转换。

> 体积说明：Dashboard chunk 约 591 KB / gzip 199 KB（含按需引入的 ECharts）；index chunk 约 1.23 MB 为原有 Element Plus 全量引入，本版本未做手动分包（`vite.config.js` 属红线不动清单）。

## 升级

按 README 的升级流程即可；本版本 tag 推送后由 CI 构建 `ghcr.io/laoxugarage/nodepool:v1.019` 镜像与 amd64 离线包并创建 Release。

```bash
sudo npup v1.019
```

## 可选后续（未纳入本版本）

- 清理 `styles.css` 中约 400 行 0 引用的旧仪表盘样式。
- 评估 ECharts / Element Plus 手动分包（需先确认再动 `vite.config.js`）。
- 动效时长与幅度进一步收敛、a11y 细化。
