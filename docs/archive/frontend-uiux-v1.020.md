# NodePool v1.020 — 前端 UI/UX 细节修正

> **历史资料，不再作为当前项目的界面标准或开发指令。** 本文记录 v1.020 的具体修正；v1.023 至 v1.028 又继续调整了侧栏、日志、设置页与响应式布局，因此本文的部分界面描述已经被后续实现取代。当前功能与界面以 `main` 分支代码及根目录 README 为准。归档时间：2026-12-02。

发布日期：2026-12-01
对应提交：`v1.020`
上一版本：[`v1.019`](../frontend-uiux-v1.019.md)（前端 UI/UX 全站改版）

本版本只处理 v1.019 上线后按五张截图反馈的细节问题：侧栏排版、版本号显示、顶栏标签位置、系统设置两列对齐、深色模式输入控件白底。**不新增功能、不改任何后端业务逻辑与接口**，改动集中在 4 个前端文件。

## 修正明细

### 1. 侧栏菜单字号偏小、不居中

`frontend/src/theme.css` 第 11.1 节：

- 菜单文字 `13px → 15.5px`（字重 650），图标 `17px → 20px`，项高 `44px → 52px`、间距 `4px → 10px`。
- 图标 + 文字作为一组水平居中，文字块固定 `min-width: 4.6em`，保证 6 个菜单的图标纵向对齐。
- `.sidebar-nav` 改为 `flex: 1` + `justify-content: center`，菜单组在侧栏垂直居中，消除「挤在上方、下方大片空白」；`WORKSPACE` 标题同步居中。
- 折叠态仅显示图标的原有逻辑保留。

### 2. 顶栏版本号显示 `vv1.019`

`frontend/src/App.vue`：模板原为 `v{{ version }}`，而 `state.version` 来自 `backend/config.py` 的 `VERSION`（本身已带 `v` 前缀），拼接后出现两个 v。改为 `{{ version }}`，fallback 统一为 `v1.0.0`。桌面顶栏与移动顶栏均显示 `v1.020`。

### 3. 三个标签移到顶栏右上角，原位置留空

- 「实时 / ECharts 渲染 / 重播动效」从仪表盘页头移到顶栏右上角：`App.vue` 新增 `#np-topbar-tools` 容器，`Dashboard.vue` 用 Vue `Teleport` 注入，因此只在仪表盘挂载时出现，其它页面顶栏保持干净。
- 标签在顶栏内压成 32px 紧凑胶囊，并补齐浅/深两套 CSS 变量，避免 Teleport 后丢失 `--card` 等变量。
- 仪表盘页头右侧清空，不再放置任何内容。
- 侧栏底部的管理员面板整体移除，该位置留空；「检查更新 / 退出登录」不丢功能，改为顶栏右上角的两个图标按钮。GitHub 与版本本来就在顶栏，不重复展示。
- 移动顶栏放置同名容器（与桌面顶栏互斥渲染，无 id 冲突），窄屏下隐藏。

### 4. 系统设置页左右两列底边不对齐

`Settings.vue` 根元素加 `np-settings-page` 类，`theme.css` 第 11.3 节只针对设置页生效：

- 两列 `align-items: stretch`，列内统一 `gap: 16px`。
- 清掉卡片内联的 `margin-top/bottom`（原本造成底部错位），统一 `margin: 0 !important`。
- 每列最后一张卡片 `flex: 1 1 auto` 撑满剩余高度，左右两列下边缘齐平。

### 5. 深色模式下输入控件初始全白、点击后才正常

两个根因均已修复：

1. **`styles.css` 后半段残留的浅色硬编码**：此前深色覆盖只处理了 `speed-*` 一批类名，漏掉 `.np-node-list { background: #fff }`（中间那块白色大面板）、`.np-filter-row`、`.np-filter-item`、`.np-file`、`.np-current`、`.np-metric`、`.el-radio-group`、`.el-input.is-disabled .el-input__wrapper`、`.el-table__row:hover` 等。第 11.5 节在 `:root[data-theme="dark"]` 下统一压成深色。
2. **输入框基础态与 focus 态打架**：`styles.css` 给 `.el-input__wrapper` 写了 `rgba(255,255,255,.92) !important`，focus 态又是 `#fff !important`，而深色覆盖只在 `is-focus` 上特异性更高，于是出现「初始白、点一下变正常」。第 11.4 节用 `:root[data-theme="dark"]` 前缀提高特异性，把基础态与 focus 态统一为 `#1c322e / #223c37`，并覆盖原生 `input/select/textarea`、下拉面板、未选中复选框以及 `input:-webkit-autofill`（浏览器自动填充刷白）。
3. 另给 `body` / `.np-main` / `.np-page` / 卡片 / 表格容器加深色兜底，杜绝整块白面板透出。

## 改动文件

| 文件 | 改动 |
|---|---|
| `frontend/src/App.vue` | 版本号前缀修正、顶栏工具容器与两个图标按钮、侧栏底部面板移除、移动顶栏同步 |
| `frontend/src/views/Dashboard.vue` | 页头标签改为 Teleport 注入顶栏，页头右侧清空 |
| `frontend/src/views/Settings.vue` | 根元素追加 `np-settings-page` 类（仅一个类名） |
| `frontend/src/theme.css` | 末尾追加第 11 节：侧栏排版、顶栏胶囊、设置页等高、深色输入控件与残留浅底覆盖 |
| `backend/config.py` | **`VERSION` 由 `v1.019` 递增为 `v1.020`**（仓库既有版本策略；仅版本标识字符串） |
| `docs/frontend-uiux-v1.020.md` | 本文件 |

## 红线（逐条可核对）

- `backend/**` 除 `config.py` 的 `VERSION` 字符串外 **0 diff**；无任何业务功能、参数、接口、设置改动。
- `frontend/src/api.js`、`vite.config.js`、`main.js`、`Dockerfile`、`docker-compose.yml`、CI 工作流全部 0 diff。
- 所有接口路径 / 入参 / 返回字段 / 8s 双轮询 / 5 个业务按钮 / 各页面 `<script setup>` 业务逻辑未改。
- 未新增任何依赖；`frontend/package.json` 与 `package-lock.json` 本版本无改动。

## 构建与验证

```bash
cd frontend
npm ci
npm run build          # 输出到 ../backend/static（与 Dockerfile 一致）
```

- `npm run build` 通过：**2185 modules，0 error**。
- 编译产物校验：`np-node-list`、`np-filter-row`、`np-settings-page`、`np-topbar-tools`、`-webkit-autofill`、`el-input__wrapper` 等规则均存在；深色选择器由 33 处增至 **100 处**。
- `theme.css` 括号 270/270 平衡，共 881 行。
- 本地构建产物输出到独立目录，未污染 `backend/static`。

## 升级

本版本 tag 推送后由 CI 构建 `ghcr.io/laoxugarage/nodepool:v1.020` 镜像与 amd64 离线包并创建 Release。

```bash
sudo npup v1.020
```
