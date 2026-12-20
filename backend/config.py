"""Runtime configuration. Everything is overridable through environment variables."""
import os
from pathlib import Path

APP_NAME = "NodePool"
VERSION = "v1.040"

REPO_URL = "https://github.com/laoXuGarage/NodePool"
UPDATE_CHECK_URL = "https://api.github.com/repos/laoXuGarage/NodePool/releases/latest"

DATA_DIR = Path(os.getenv("NODEPOOL_DATA_DIR", "./data")).resolve()
CONFIG_DIR = Path(os.getenv("NODEPOOL_CONFIG_DIR", str(DATA_DIR / "config"))).resolve()
LOG_DIR = Path(os.getenv("NODEPOOL_LOG_DIR", str(DATA_DIR / "logs"))).resolve()
BACKUP_DIR = Path(os.getenv("NODEPOOL_BACKUP_DIR", str(DATA_DIR / "backup"))).resolve()
SUB_DIR = DATA_DIR / "sub"

DB_PATH = Path(os.getenv("NODEPOOL_DB", str(DATA_DIR / "nodepool.db"))).resolve()

ADMIN_PASSWORD = os.getenv("NODEPOOL_ADMIN_PASSWORD", "nodepool")
SECRET_KEY = os.getenv("NODEPOOL_SECRET", "nodepool-default-secret-change-me")
SESSION_HOURS = int(os.getenv("NODEPOOL_SESSION_HOURS", "72"))

# Testing engine: "mihomo" (full protocol support, needs the core binary) or "tcp"
TEST_ENGINE = os.getenv("NODEPOOL_TEST_ENGINE", "mihomo").lower()
MIHOMO_BIN = os.getenv("NODEPOOL_MIHOMO_BIN", "/usr/local/bin/mihomo")
MIHOMO_API = os.getenv("NODEPOOL_MIHOMO_API", "http://127.0.0.1:9090")
MIHOMO_BASE_PORT = int(os.getenv("NODEPOOL_MIHOMO_BASE_PORT", "31000"))
MIHOMO_BATCH = int(os.getenv("NODEPOOL_MIHOMO_BATCH", "80"))

# 优质节点口径：最近一轮检测有通过业务，且通过业务的平均延迟 ≤ 该值（ms）。
PREMIUM_LATENCY_MS = int(os.getenv("NODEPOOL_PREMIUM_LATENCY_MS", "250"))

# One fixed client identity: airports score/risk-control repeated UA switching, and
# Clash-family clients get the most complete node list from most panels.
HTTP_UA = os.getenv("NODEPOOL_UA", "clash-verge/v1.19.6")

# 首批业务：标签只代表业务访问能力，不代表满足订阅延迟要求。
# max_latency 为该业务独立的最大允许下发延迟（ms），筛选阶段使用。
DEFAULT_GROUPS = [
    {
        "name": "Google",
        "ident": "GG",
        "url": "https://www.google.com/favicon.ico",
        "expect_status": "200-399",
        "max_latency": 1000,
        "sort_order": 1,
    },
    {
        "name": "YouTube",
        "ident": "YT",
        "url": "https://www.youtube.com/generate_204",
        "expect_status": "200-399,204",
        "max_latency": 1000,
        "sort_order": 2,
    },
    {
        "name": "ChatGPT",
        "ident": "GPT",
        "url": "https://chatgpt.com/",
        "expect_status": "200-399",
        "max_latency": 1000,
        "sort_order": 3,
        # 专项业务兼容性标签：只检测记录，不参与机场评分
        "score_enabled": 0,
    },
    {
        "name": "GitHub",
        "ident": "GH",
        "url": "https://github.com/favicon.ico",
        "expect_status": "200-399",
        "max_latency": 1000,
        "sort_order": 4,
    },
    {
        "name": "Telegram",
        "ident": "TG",
        "url": "https://telegram.org/",
        "expect_status": "200-399",
        "max_latency": 1000,
        "sort_order": 5,
    },
]

# 机场节点名过滤：命中任一关键词的节点整条不导入，既不检测也不下发
DEFAULT_FILTER_KEYWORDS = [
    "官网", "工单", "客服", "下载", "失效", "复制", "客户端",
    "如果", "网站", "剩余", "套餐", "重置", "到期", "流量",
]

# 公共下载测速源：全部为直连 HTTPS，不需要注册或自建服务器。
# priority 0 = 主测速源（亚洲/欧洲各一组），1 = 备用；首次使用前必须通过健康检查。
DEFAULT_SPEED_SOURCES = [
    {"name": "Vultr 新加坡", "region": "SG", "priority": 0,
     "url": "https://sgp-ping.vultr.com/vultr.com.100MB.bin"},
    {"name": "OVHcloud 新加坡", "region": "SG", "priority": 0,
     "url": "https://sin1-sgp.speedtest.network.ovh.net/files/100Mb.dat"},
    {"name": "Hetzner 纽伦堡", "region": "DE", "priority": 0,
     "url": "https://nbg1-speed.hetzner.com/100MB.bin"},
    {"name": "Hetzner 法尔肯施泰因", "region": "DE", "priority": 1,
     "url": "https://fsn1-speed.hetzner.com/100MB.bin"},
    {"name": "OVHcloud 法国", "region": "FR", "priority": 1,
     "url": "https://lil2-gra.speedtest.network.ovh.net/files/100Mb.dat"},
    {"name": "Vultr 东京", "region": "JP", "priority": 1,
     "url": "https://hnd-jp-ping.vultr.com/vultr.com.100MB.bin"},
    {"name": "Vultr 洛杉矶", "region": "US", "priority": 1,
     "url": "https://lax-ca-us-ping.vultr.com/vultr.com.100MB.bin"},
    {"name": "Hetzner 俄勒冈", "region": "US", "priority": 1,
     "url": "https://hil-speed.hetzner.com/100MB.bin"},
]

DEFAULT_SETTINGS = {
    # 检测并发与节奏
    "global_concurrency": "10",
    "group_concurrency": "5",
    "ip_concurrency": "1",
    "subnet_concurrency": "2",
    "request_interval_min_ms": "200",
    "request_interval_max_ms": "800",
    "test_timeout": "8",
    "test_interval_minutes": "30",
    "test_on_start": "1",
    "history_days": "30",
    "dispersion_mask": "24",
    # 业务检测：每业务每轮尝试次数，至少成功次数才判定通过
    "detect_attempts": "3",
    "detect_pass_min": "2",
    # 订阅发布
    "sub_name": "NodePool Unified",
    "sub_token": "",
    "sub_filter_keywords": "",
    "sub_filter_speed_levels": "",
    "sub_required_groups": "",
    # 下载测速
    "speed_enabled": "1",
    "speed_primary_sources": "3",
    "speed_connections": "4",
    "speed_parallel_nodes": "4",
    "speed_warmup_seconds": "1",
    "speed_sample_seconds": "10",
    "speed_connect_timeout": "5",
    "speed_total_timeout": "12",
    "speed_retry": "0",
    "speed_early_stop_seconds": "2",
    "speed_fail_fast_seconds": "4",
    "speed_schedule_enabled": "1",
    "speed_timezone": "Asia/Shanghai",
    "speed_window_start": "18:00",
    "speed_window_end": "23:30",
    "speed_schedule_every_days": "3",
    "speed_schedule_last_date": "",
    "speed_traffic_limit_mb": "16",
    "speed_rate_limit_mb_s": "10",
    "speed_result_ttl_days": "4",
    # 四档速度阈值，单位 MB/s（512 KB/s = 0.5 MB/s）
    "speed_grade_excellent": "3",
    "speed_grade_good": "1.2",
    "speed_grade_poor": "0.5",
}

for _d in (DATA_DIR, CONFIG_DIR, LOG_DIR, BACKUP_DIR, SUB_DIR):
    _d.mkdir(parents=True, exist_ok=True)
