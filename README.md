# NodePool

轻量级多机场订阅节点池：汇总机场节点 → 独立业务检测并打标签 → 按业务门槛筛选 → 输出统一订阅。订阅拉取、节点检测、筛选、发布四条链路职责独立、互不隐式触发。

单 Docker 容器运行，SQLite 存业务数据，前端由后端直接托管；离线包仅提供 `linux/amd64`。

## 界面预览

![NodePool 界面轮播预览](docs/images/preview.gif)

![仪表盘](docs/images/dashboard.png)

![缓存池节点列表](docs/images/nodes.png)

![机场管理](docs/images/airports.png)

![节点标签与测速](docs/images/groups.png)

![订阅输出](docs/images/subscription.png)

![系统设置](docs/images/settings.png)

## 默认业务

| 业务 | 标签 | 探测目标 |
| --- | --- | --- |
| Google | `GG` | `https://www.google.com/favicon.ico` |
| YouTube | `YT` | `https://www.youtube.com/generate_204` |
| ChatGPT | `GPT` | `https://chatgpt.com/` |
| GitHub | `GH` | `https://github.com/favicon.ico` |
| Telegram | `TG` | `https://telegram.org/` |

- 每项业务独立检测，每轮尝试 3 次，至少 2 次成功判定通过；失败、超时、无效响应不计成功。
- 延迟取成功请求中的最低响应延迟 MIN；默认每 30 分钟自动检测一次，也支持手动检测。
- 标签只代表业务访问能力。后台可勾选「下发标签要求」：已勾选业务按 **AND** 组合，必须同时具备标签且 MIN ≤ 该业务门槛；未勾选业务不作要求。修改门槛或勾选后直接重新筛选，无需重新检测。

## 快速开始（Docker Compose，推荐）

```bash
# 1. 准备 compose 文件目录（位置随意，与数据目录无关）并拉取文件
mkdir -p /opt/nodepool
cd /opt/nodepool
curl -fsSLO https://raw.githubusercontent.com/laoXuGarage/NodePool/main/docker-compose.yml
curl -fsSL  https://raw.githubusercontent.com/laoXuGarage/NodePool/main/.env.example -o .env

# 2. 编辑 .env：至少改 NODEPOOL_ADMIN_PASSWORD 与 NODEPOOL_SECRET；
#    数据持久化目录由 NODEPOOL_DATA_ROOT 指定，默认 /opt/nodepool，可改到数据盘。

# 3. 启动
docker compose up -d
```

打开 `http://<主机IP>:11020`，用 `.env` 中的管理密码登录（默认 `nodepool`）。

## 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `NODEPOOL_IMAGE` | `ghcr.io/laoxugarage/nodepool:latest` | 镜像地址，可锁定为版本标签 |
| `NODEPOOL_PORT` | `11020` | 宿主机端口（容器内为 `8080`） |
| `NODEPOOL_DATA_ROOT` | `/opt/nodepool` | 持久化数据根目录，与 compose 文件目录分离 |
| `NODEPOOL_ADMIN_PASSWORD` | `nodepool` | 首次登录管理密码，登录后可在后台修改 |
| `NODEPOOL_SECRET` | 内置默认值 | 会话签名密钥，生产环境务必改为随机串 |
| `NODEPOOL_TEST_ENGINE` | `mihomo` | `mihomo` 全协议检测；`tcp` 仅连通性 |
| `TZ` | `Asia/Shanghai` | 时区 |

持久化目录结构（`NODEPOOL_DATA_ROOT` 下）：

```
NODEPOOL_DATA_ROOT/
├── data/     # SQLite 数据库、订阅输出
├── config/   # 配置与内核工作目录
├── logs/     # 运行日志
└── backup/   # 备份文件
```

容器重建不丢数据；升级镜像不清空机场、缓存、检测历史与订阅设置。

## 离线安装（无法拉取 GHCR 时）

在 [Releases](https://github.com/laoXuGarage/NodePool/releases) 下载 amd64 包 `nodepool-<版本>-amd64.tar.gz`，在主机上导入：

```bash
docker load < nodepool-v1.000-amd64.tar.gz
```

然后把 `.env` 里的 `NODEPOOL_IMAGE` 指向包内标签，再 `docker compose up -d`。

## 升级

安装一次升级脚本：

```bash
sudo curl -fsSL -o /usr/local/bin/npup \
  https://raw.githubusercontent.com/laoXuGarage/NodePool/main/upgrade.sh
sudo chmod +x /usr/local/bin/npup
```

之后升级：

```bash
sudo npup            # 更新到 .env 中指定的镜像标签（latest = 最新版）
sudo npup v1.000    # 锁定到指定版本，脚本会改写 .env 再升级
```

脚本优先 `docker compose pull`；拉取失败时自动下载对应 Release 的 amd64 离线包 `docker load`，最后重建容器。

## 使用流程

1. **机场管理**：添加机场名称与订阅地址，设置拉取周期（或每天定时），保存后手动拉取。
2. **等待缓存**：拉取成功显示节点数；失败保留旧缓存并显示原因。
3. **业务检测**：仪表盘「立即检测」，或等待 30 分钟定时检测；运行中可暂停、继续、停止。
4. **订阅输出**：在订阅输出页确认「下发标签要求」与过滤规则，复制 `/sub/all` 地址到客户端；支持 Clash / Mihomo、sing-box、Base64、Loon 格式。

更多设计与链路说明见 [docs/rebuild-plan.md](docs/rebuild-plan.md)。
