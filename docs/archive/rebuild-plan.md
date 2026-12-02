# NodePool 重建方案

> **历史资料，不得作为当前代码清理、功能删除或开发施工指令。** 本文只记录 NodePoolME v1.8.7 向独立 NodePool 仓库重建时的方案。文中的“删除”“迁移”“最终 schema”和验收要求均属于该次重建的原始语境。
>
> 当前 NodePool 已包含近 7 天机场质量评分、独立下载测速、完整检测正常结束后的自动重建、单节点补测成功后的自动重建和 Loon 输出。本文关于删除旧评分模块、独立 `job_publish`、检测结束后不发布、测速归属以及 Loon 仍属计划等描述，不再适用于当前实现；这些内容只用于理解重建背景，不能据此删除评分、测速、业务检测、数据库、测试或任何现有功能。现行功能以根目录 README 和当前代码为准。归档时间：2026-12-02。
>
> 原始基线：NodePoolME v1.8.7（commit `e721797`）。原仓库 `laoXuGarage/NodePoolME` 保持不变，原方案在独立新仓库 `NodePool` 中按需迁移成熟功能，不整体复制旧项目。

## 1. 目标与边界

### 1.1 项目定位
NodePool 是一个轻量级多机场订阅节点池：汇总机场节点、检测节点的业务访问能力、添加业务标签，并按用户设置筛选后发布订阅。

### 1.2 重建目标
- 以 v1.8.7 为参考，保留成熟且仍然需要的功能，清理后续迭代产生的废弃代码、重复逻辑和冗余模块。
- 建立结构干净、职责清晰、运行稳定的新项目：独立仓库、独立版本、独立数据库、独立 Docker 镜像。
- 一次性完成重建与新检测机制，不拆分多批施工。

### 1.3 明确不做
- 不改动、不迁移原 NodePoolME 仓库的任何内容。
- 不把旧项目整包复制；只迁移经过验证、仍然需要的模块。
- 不保留旧评分/成熟度模型、旧降级态、已废弃的检测机制。

## 2. v1.8.7 现状分析

### 2.1 后端模块清单（8129 行 Python）

| 模块 | 职责 | 处置 |
| --- | --- | --- |
| `parsers/subscription.py` (723) | 多协议链接/Clash YAML 解析、fingerprint、节点构造、各格式导出辅助 | **迁移**（成熟稳定） |
| `testers/engine.py` (338) | Mihomo/TCP 双引擎、SOCKS 绑定、状态码/正文/延迟判定 | **迁移** |
| `testers/speedtest.py` (935) | 下载测速源健康检查、多连接测速、四档评级、结果 TTL | **迁移**（成熟） |
| `services/fetcher.py` (560) | 机场下载→解析→关键词过滤→事务性入库、流量信息、拉取日志 | **迁移并解耦** |
| `subscriptions/builder.py` (1015) | 结果汇总、准入筛选、命名、Clash/Singbox/Base64/Loon 生成、原子下发、快照历史 | **迁移并解耦** |
| `scheduler/manager.py` (887) | 拉取/检测/下发/维护调度、批次状态、暂停/继续/停止、分散调度 | **重写**（耦合核心，按三条独立链路拆分） |
| `api/routes.py` (1611) | 全部 HTTP 接口、仪表盘统计、更新检查、备份恢复 | **拆分重写**，按域分路由 |
| `database/db.py` (601) | SQLite schema、迁移、设置、日志、历史清理 | **迁移并精简**（去掉旧迁移包袱与废弃表） |
| `api/auth.py` (82) | 会话 Cookie 鉴权、密码哈希、订阅 Token | **迁移** |
| `services/runtime_gate.py` (47) | 检测与测速互斥闸 | **迁移**（仅做并发互斥，不做触发） |
| `services/speed_queue.py` (470) | 测速队列、晚高峰窗口调度、新节点/全量测速 | **迁移并解耦** |
| `scoring/eligibility.py` (274) | 成熟度/覆盖率准入、异常区间、快照抽样 | **删除**（旧评分逻辑） |
| `scoring/sampler.py` (169) | 计划分段、采样点、数据状态分级 | **删除**（旧评分逻辑） |
| `models/schemas.py` (138) | Pydantic 请求模型 | **迁移并精简** |
| `config.py` (138) | 环境变量、默认设置、默认标签/测速源 | **迁移并精简** |

### 2.2 前端
Vue3 + Element Plus 七页面：登录、仪表盘、机场管理、缓存池、节点标签、订阅输出、系统设置。**页面结构沿用**，接口按新后端路由对齐；仪表盘移除成熟度/覆盖率/计划基线相关展示。

### 2.3 识别出的耦合点（必须切断）

v1.8.7 中订阅链路与检测链路存在以下隐式/显式互调：

| # | 位置 | 旧行为 | 问题 |
| --- | --- | --- | --- |
| C1 | `scheduler/manager.py` `_run_cycle` 末尾 | 检测批次完成后直接 `builder.publish()` | 检测反向触发订阅下发 |
| C2 | `scheduler/manager.py` `job_publish` | 定时下发前先 `run_cycle(force=True)` 强制全量检测 | 发布反向触发检测 |
| C3 | `services/fetcher.py` `reclassify_airport` / `admit_filtered_node` | 过滤归类/手动准入后直接 `builder.publish()` | 拉取/维护动作触发下发 |
| C4 | `main.py` 启动迁移后 | 迁移完成即 `builder.publish()` | 启动链路隐式下发 |
| C5 | `routes.py` 机场启停、恢复备份后 | 直接 `builder.publish()` | 管理动作隐式下发（保留为显式手动重建入口，不自动触发） |
| C6 | `speed_queue.py` | 测速与检测共用引擎闸与状态对象，互相等待 | 保留互斥，但状态归属与触发关系要理清 |
| C7 | 仪表盘 `scoring` 成熟度/覆盖率 | 依赖 `schedule_history`、`run_events`、采样模型 | 旧评分逻辑，整体移除 |

### 2.4 旧机制/旧逻辑清理清单

- **旧评分模型**：`scoring/` 整模块；仪表盘成熟度分、覆盖率、数据状态分级、计划基线推定、`schedule_history` 表与相关 API。
- **旧降级态**：`degraded` 状态迁移残留；节点状态只保留 `available / unavailable / unknown`。
- **旧五档速度**：历史五档（含 `medium`/紫色优）迁移残留；只保留四档 优/良/差/劣。
- **旧组级节奏**：`test_groups.interval_minutes` 已不再生效，字段移除；批次节奏全局统一。
- **旧延迟方案**：旧双目标（Google/Wikipedia）延迟探测与连续失败状态判定移除；统一为五业务独立可达性检测，MIN 成功延迟仅作记录与筛选门槛依据。
- **冗余迁移代码**：多代数据库 ALTER 迁移、默认值回拨补丁、旧 URL 改写；新库直接建最终 schema，不背历史迁移包袱。

## 3. 强制架构：订阅与检测彻底解耦

### 3.1 三条独立链路

```
┌──────────────┐   写入 airports / nodes / filtered / fetch_logs
│  ① 拉取链路  │ ───────────────────────────────────────────────▶  SQLite
│  fetch job   │                                                     │
└──────────────┘                                                     │
                                                                      │ 只读现有节点
┌──────────────┐   读取 nodes / airports                              ▼
│  ② 检测链路  │ ───────────────────────────────────────▶  results /
│  detect job  │ ◀── 不调用拉取、不触发下发                  batches / nodes.last_tested_at
└──────────────┘
                                                                      │ 只读最新结果
┌──────────────┐   读取 nodes + results + speed                       ▼
│  ③ 发布链路  │ ◀── 不调用拉取、不触发检测                  订阅文件 + meta.json
│  publish job │                                                     share_history
└──────────────┘
```

- **拉取（fetch）**：只负责按机场订阅地址下载、解析、过滤、入库。不触发检测，不触发发布，不重新解析已有节点之外的内容。
- **检测（detect）**：只对当前节点池中**已经存在**的节点做延迟探测与业务标签检测。不触发机场拉取、订阅刷新或节点重新解析；检测结果更新不反向触发拉取。
- **发布（publish）**：只基于库内已有节点与最新检测/测速结果生成订阅文件。不强制先跑检测；不触发拉取。
- **测速（speed）**：作为检测体系下的独立子任务，只对池内现有节点测速；与常规检测共用引擎互斥闸，互不触发。

### 3.2 关联方式（允许）

三条链路只通过**数据库数据**关联，不通过代码调用关联：
- 节点以 `nodes.id / airport_id` 为主键；检测结果、测速结果、发布快照均以 `node_id` 外键引用。
- 发布读取最新一轮延迟/标签/测速结果；拉取产生新节点后，由下一次独立检测周期自然纳入，不在拉取链路内自动补测。
- 并发互斥仅通过 `runtime_gate` 阻止引擎/端口冲突，不构成触发关系。

### 3.3 解耦约束（代码级强制）

| 约束 | 实现方式 |
| --- | --- |
| 检测不得拉起拉取/刷新/重解析 | `detect` 模块不得 import `fetch`；检测候选只来自库内 `nodes` |
| 拉取不得触发全量检测 | `fetch` 模块不得 import `detect`/`publish`；完成后不调用检测/下发 |
| 检测结果不得反向触发拉取 | `detect` 不持有 `fetch` 引用；结果只写结果表 |
| 发布不得强制检测 | `publish` 不 import `detect`；定时发布只重建当前库内结果 |
| 不允许隐式互调 | 架构测试静态扫描各模块 import 关系，并对入口函数做调用间谍校验 |

## 4. 新仓库结构

```
NodePool/
├── backend/
│   ├── main.py                  # 应用入口、生命周期、静态资源挂载
│   ├── config.py                # 环境变量与默认配置（精简）
│   ├── database/
│   │   └── db.py                # SQLite schema、连接、设置、日志、清理
│   ├── models/
│   │   └── schemas.py           # Pydantic 模型（精简）
│   ├── api/
│   │   ├── auth.py              # 鉴权（迁移）
│   │   ├── deps.py
│   │   ├── routers/
│   │   │   ├── airports.py      # 机场管理 + 手动拉取 + 过滤准入
│   │   │   ├── groups.py        # 业务标签管理
│   │   │   ├── nodes.py          # 缓存池查询 + 单节点检测
│   │   │   ├── detect.py         # 检测批次控制（启动/暂停/继续/停止/状态）
│   │   │   ├── publish.py        # 订阅信息、手动重建、定时发布配置
│   │   │   ├── speed.py         # 测速源/队列/单节点/全量/新节点
│   │   │   ├── settings.py      # 后台设置读写
│   │   │   ├── system.py         # 日志、备份、恢复、健康检查
│   │   │   └── sub.py            # 对外订阅下发路由（/sub/all/...）
│   ├── fetch/
│   │   └── service.py            # 下载/解析/过滤/入库（只写库，不调检测/发布）
│   ├── detect/
│   │   ├── service.py            # 延迟双目标 + 标签批次、批次状态控制
│   │   └── state.py              # 批次运行时状态（进度/当前节点/暂停停止）
│   ├── speed/
│   │   ├── queue.py              # 测速队列与窗口调度
│   │   └── speedtest.py          # 测速引擎（迁移）
│   ├── publish/
│   │   └── builder.py            # 准入筛选/命名/多格式生成/原子下发/快照
│   ├── parsers/
│   │   └── subscription.py      # 协议解析（迁移）
│   ├── testers/
│   │   └── engine.py             # 检测引擎（迁移）
│   ├── services/
│   │   └── runtime_gate.py       # 引擎互斥闸（迁移）
│   └── scheduler/
│       └── manager.py             # 四个独立 job + 维护 job，互不调用
├── frontend/                     # Vue3 + Element Plus（沿用七页面，对齐新路由）
├── tests/                        # 单元/契约/解耦架构测试
├── Dockerfile                    # 前端构建 + Python 运行时 + mihomo（amd64）
├── docker-compose.yml
├── requirements.txt
├── .github/workflows/
│   └── docker-publish.yml         # 测试 + 构建镜像 + amd64 离线包
├── docs/
└── README.md
```

## 5. 数据库设计（最终 schema，无历史迁移包袱）

保留表：

- `settings`：键值设置。
- `airports`：机场（名称、地址、启用、节奏、每日时刻、过滤关键词、流量/到期元数据、计数、最后状态）。
- `fetch_logs`：拉取历史。
- `nodes`：池内节点（机场、名称、协议、服务器、端口、fingerprint、参数、区域、延迟、检测时间）。
- `airport_filtered_nodes`：被关键词过滤/手动准入的节点。
- `test_groups`：业务标签（名称、标识、URL、方法、超时、状态码/正文、独立下发门槛、启用、排序）。
- `results`：业务检测结果（节点、标签、批次、是否通过、MIN 成功延迟、尝试次数、成功次数、错误、时间）。
- `batches`：检测批次留档。
- `speed_sources` / `speed_source_checks` / `speed_runs` / `speed_samples`：测速源与测速结果。
- `share_history`：发布/可用占比快照（仪表盘趋势）。
- `logs`：系统日志。

移除表：`schedule_history`、`run_events`（旧评分/异常区间专用）。

## 6. 检测机制（新）

### 6.1 业务检测（判断节点访问能力）
- 首批业务：Google `GG`、YouTube `YT`、ChatGPT `GPT`、GitHub `GH`、Telegram `TG`；各业务独立检测、互不影响。
- 每业务每轮默认尝试 3 次（可配），至少成功 `detect_pass_min`（默认 2）次才判定通过；失败、超时、无效响应不计成功。
- 延迟统计取成功请求中的最低响应延迟 MIN；结果完整后单事务统一提交，停止/失败不覆盖上一份有效结果。
- 检测通过加对应业务标签，不通过移除对应标签；标签只代表业务访问能力，不代表满足下发延迟要求。

### 6.2 发布准入门槛（筛选阶段，不参与检测判定）
- 每项业务独立设置最大允许下发延迟；节点必须具备该业务标签且 MIN 延迟 ≤ 该业务门槛才算该业务达标。
- 后台可勾选「下发标签要求」：已勾选业务按 **AND** 组合，必须全部达标；未勾选业务不作要求；一个都不勾则不做业务标签约束（至少有一个业务达标即可）。
- 修改门槛或勾选要求后直接重新筛选生成订阅，无需重新检测。
- 标签并发：全局并发、单节点锁、单 IP/子网并发分层限流；同端点节点分散打散。

### 6.3 批次控制
- 批次记录总数/已完成/延迟进度/标签进度/当前节点/阶段；支持暂停、继续、停止（按当前进度结束，不补发检测）。
- 批次结束**只更新节点与结果表**，不调用发布；订阅是否下发由发布链路独立决定。

### 6.4 单节点检测
- 详情弹窗可单独对某节点跑 `all / latency / tags`，复用同一引擎与互斥闸；不影响全量批次，不触发拉取。

## 7. 调度设计（独立 job）

| Job | 周期 | 职责 | 禁止动作 |
| --- | --- | --- | --- |
| `job_fetch` | 每分钟检查到期机场 | 拉取到期/手动机场，写入节点 | 不调检测、不调发布 |
| `job_detect` | 按 `test_interval_minutes` | 对池内现有节点跑延迟+标签批次 | 不拉取、不发布 |
| `job_speed` | 晚高峰窗口/间隔/新节点 | 对池内现有节点测速 | 不拉取、不触发检测 |
| `job_publish` | 每日时刻或固定间隔（可关） | 按库内最新结果重建订阅文件 | 不强制检测、不拉取 |
| `job_maintenance` | 每 6 小时 | 清理过期历史、孤儿结果 | — |

- 启动时 `test_on_start` 只决定是否首次自动跑检测周期；拉取与发布各自独立开关。
- 检测与测速通过 `runtime_gate` 互斥等待，等待关系不产生触发。

## 8. 发布设计

- 准入：勾选要求的业务全部达标（标签 + 各自门槛）；标签标识段参与命名；速度档位/关键词过滤在发布层剔除。
- 格式：Clash、Singbox、Base64；Loon 计划沿用。
- 原子写入：先写临时文件再 `os.replace`；空结果且已有线上订阅时保留旧订阅并记快照。
- 入口：手动「重建订阅」、定时发布；机场启停/过滤归类/准入等管理动作**不再自动下发**，由用户手动或定时发布生效。

## 9. 接口规划（按域拆分）

- 鉴权：`POST /api/auth/login`、`/logout`、`GET /auth/me`、`POST /auth/password`。
- 机场：`GET/POST /api/airports`、`PATCH/DELETE /api/airports/{id}`、`POST /airports/{id}/fetch`、过滤列表/准入、拉取日志。
- 标签：`GET/POST /api/groups`、`PATCH/DELETE /api/groups/{id}`。
- 缓存池：`GET /api/nodes`、`GET /api/nodes/{id}`、`POST /api/nodes/{id}/test`。
- 检测：`POST /api/run`、`/run/pause`、`/run/resume`、`/run/stop`、`GET /api/runtime`。
- 发布：`GET/PATCH /api/subscription`、`POST /api/subscription/rebuild`。
- 测速：`/api/speed/overview|sources|queue|nodes|sources/{id}|sources/check|test|run/all|run/new|airports/{id}|node/{id}`。
- 设置：`GET/PATCH /api/settings`。
- 系统：`/api/logs`、`/api/system/backup`、`/api/system/backup/download`、`/api/system/restore`、`/healthz`。
- 对外订阅：`/sub/all[/{token}[/{fmt}]]`。

## 10. 工程与交付

- 版本：独立版本号体系（v1.000 起）；独立数据库文件名；独立镜像 `ghcr.io/<owner>/nodepool`。
- 离线包：仅 amd64。
- 测试：解析/引擎/准入/过滤/调度契约/解耦架构测试；CI 在 tag 时跑测试并构建镜像与离线包。
- 配置：环境变量覆盖数据/配置/日志/备份目录、管理员密码、密钥、引擎类型、mihomo 路径与端口。

## 11. 验收标准

1. `fetch / detect / publish / speed` 四模块 import 关系符合第 3.3 节约束，架构测试通过。
2. 拉取完成后不产生检测/发布调用；检测完成后不产生发布/拉取调用；定时发布不强制检测。
3. 保留功能可用：机场增删改与手动/定时拉取、多协议解析、关键词过滤与手动准入、五业务检测、AND 标签要求筛选、测速四档、多格式订阅生成与下发、后台设置、备份恢复、系统日志。
4. 旧评分模块、旧降级态、五档残留、组级节奏、历史迁移包袱均不存在。
5. 后端测试全部通过；前端可构建；Docker 镜像由 CI 构建（沙箱内不做嵌套构建）。
