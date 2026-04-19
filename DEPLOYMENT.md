# 统一监控与告警治理平台 — 部署文档

> **版本**: V1.0  
> **日期**: 2026-04-19  
> **适用对象**: 研究生原型项目 / 小型机房与实验环境  
> **技术栈**: NetBox + Prometheus + Alertmanager + Grafana + Alloy + Loki + FastAPI

---

## 目录

- [1. 部署概述](#1-部署概述)
- [2. 环境要求](#2-环境要求)
- [3. 前置准备](#3-前置准备)
- [4. 部署步骤](#4-部署步骤)
- [5. 服务配置详解](#5-服务配置详解)
- [6. 验证与测试](#6-验证与测试)
- [7. 日常运维](#7-日常运维)
- [8. 故障排查](#8-故障排查)
- [9. 安全加固](#9-安全加固)
- [10. 附录](#10-附录)

---

## 1. 部署概述

### 1.1 架构总览

```
                        ┌──────────────────────────────────────────────────────────┐
                        │                    控制节点 (ops-core)                     │
                        │                                                          │
  ┌─────────┐           │  ┌──────────┐   ┌────────────┐   ┌──────────────────┐   │
  │ NetBox  │◄──────────┼──│  FastAPI  │──▶│ Prometheus │──▶│  Alertmanager    │   │
  │ :8000   │           │  │  :8080    │   │  :9090     │   │  :9093           │   │
  └────┬────┘           │  └─────┬─────┘   └────────────┘   └────────┬─────────┘   │
       │                │        │                                     │             │
       │                │        │           ┌────────────┐            │             │
       │                │        ├──────────▶│   Grafana  │            │             │
       │                │        │           │  :3000     │            │             │
       │                │        │           └─────┬──────┘            │             │
       │                │        │                 │                   │             │
  ┌────▼────┐           │  ┌─────▼─────┐    ┌─────▼──────┐           │             │
  │PostgreSQL│          │  │   Redis    │    │    Loki    │           │             │
  │ :5432   │           │  │  :6379     │    │  :3100     │           │             │
  └─────────┘           │  └───────────┘    └──────┬─────┘           │             │
                        │                         │                  │             │
                        │                   ┌─────▼──────┐          │             │
                        │                   │   Alloy    │          │             │
                        │                   │  :12345    │          │             │
                        │                   └────────────┘          │             │
                        └──────────────────────────────────────────────────────────┘
                                                    │
                              ┌─────────────────────┼─────────────────────┐
                              │                     │                     │
                        ┌─────▼─────┐         ┌────▼──────┐        ┌────▼──────┐
                        │  node-1   │         │  node-2   │        │  node-3   │
                        │exporter+  │         │exporter+  │        │exporter+  │
                        │  Alloy    │         │  Alloy    │        │  Alloy    │
                        │  :9100    │         │  :9100    │        │  :9100    │
                        └───────────┘         └───────────┘        └───────────┘
```

### 1.2 服务清单

| 服务 | 端口 | 协议 | 用途 |
|------|------|------|------|
| FastAPI (app) | 8080 | HTTP | 业务API、Webhook接收、事件处理 |
| NetBox | 8000 | HTTP | 资产管理CMDB |
| Prometheus | 9090 | HTTP | 指标采集与规则评估 |
| Alertmanager | 9093 | HTTP | 告警治理与通知路由 |
| Grafana | 3000 | HTTP | 统一可视化看板 |
| Loki | 3100 | HTTP | 日志存储与查询 |
| Alloy | 12345 | HTTP | 日志采集Agent |
| PostgreSQL | 5432 | TCP | NetBox + 平台数据库 |
| Redis | 6379 | TCP | NetBox缓存 + Celery |
| node-exporter | 9100 | HTTP | 主机指标导出 |

### 1.3 数据流向

```
NetBox ──(REST API)──▶ FastAPI ──(file_sd)──▶ Prometheus ──(rules)──▶ Alertmanager
                         │                                            │
                         │         ┌──────────────────────────────────┘
                         │         │ (Webhook)
                         ▼         ▼
                    raw_alert ──▶ normalized_event ──▶ Incident
                                                         │
                                                         ▼
                                                   Runbook Engine
                                                         │
                                                         ▼
                                                  runbook_execution
                                                         │
                                                         ▼
                                              NetBox Journal (回写)
```

---

## 2. 环境要求

### 2.1 硬件要求

| 资源 | 最低配置 | 推荐配置 |
|------|----------|----------|
| CPU | 2 核 | 4 核 |
| 内存 | 4 GB | 8 GB |
| 磁盘 | 20 GB | 50 GB SSD |
| 网络 | 100 Mbps | 1 Gbps |

### 2.2 软件要求

| 软件 | 最低版本 | 验证命令 |
|------|----------|----------|
| Docker Engine | 24.0+ | `docker --version` |
| Docker Compose | V2 (插件模式) | `docker compose version` |
| Bash | 4.0+ | `bash --version` |
| curl | 任意版本 | `curl --version` |

> **重要**: 必须使用 `docker compose`（V2 插件），不支持旧版 `docker-compose`（V1）。

### 2.3 操作系统支持

| 系统 | 状态 | 备注 |
|------|------|------|
| Ubuntu 22.04 LTS | ✅ 推荐 | 生产验证 |
| Ubuntu 24.04 LTS | ✅ 支持 | — |
| Debian 12 | ✅ 支持 | — |
| CentOS Stream 9 | ✅ 支持 | 需手动安装 Docker |
| RHEL 9 | ✅ 支持 | 需手动安装 Docker |
| macOS (M1/M2) | ⚠️ 可用 | 部分镜像需确认 arm64 兼容 |
| Windows + WSL2 | ⚠️ 可用 | 需在 WSL2 内操作 |

### 2.4 网络要求

| 方向 | 端口 | 用途 |
|------|------|------|
| 入站 | 8080 | FastAPI API (对外) |
| 入站 | 3000 | Grafana (对外) |
| 入站 | 8000 | NetBox (按需开放) |
| 入站 | 9090 | Prometheus (建议仅内网) |
| 入站 | 9093 | Alertmanager (建议仅内网) |
| 出站 | 443 | Docker Hub 镜像拉取 |

---

## 3. 前置准备

### 3.1 安装 Docker (Ubuntu/Debian)

```bash
# 卸载旧版本
sudo apt-get remove -y docker docker-engine docker.io containerd runc 2>/dev/null

# 安装依赖
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg

# 添加 Docker 官方 GPG 密钥
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | \
  sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg

# 添加 Docker 仓库
echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
  https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

# 安装 Docker Engine + Compose 插件
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# 将当前用户加入 docker 组 (免 sudo)
sudo usermod -aG docker $USER
newgrp docker

# 验证
docker --version
docker compose version
docker run --rm hello-world
```

### 3.2 安装 Docker (CentOS/RHEL)

```bash
# 添加 Docker 仓库
sudo yum install -y yum-utils
sudo yum-config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo

# 安装
sudo yum install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# 启动
sudo systemctl start docker
sudo systemctl enable docker

# 将当前用户加入 docker 组
sudo usermod -aG docker $USER
newgrp docker

# 验证
docker --version
docker compose version
```

### 3.3 获取项目代码

```bash
# 方式一：从代码仓库克隆
git clone <仓库地址> unified-monitoring-platform
cd unified-monitoring-platform

# 方式二：直接复制项目目录
cp -r /path/to/unified-monitoring-platform ./
cd unified-monitoring-platform
```

### 3.4 目录结构确认

```bash
# 确认项目结构完整
ls -la
# 应看到以下关键文件/目录：
# ├── docker-compose.yml
# ├── Dockerfile
# ├── deploy.sh
# ├── .env.example
# ├── README.md
# ├── app/
# ├── configs/
# ├── runbooks/
# └── tests/

# 确认所有文件存在
find . -type f -not -path '*/__pycache__/*' | wc -l
# 应输出约 35 个文件
```

---

## 4. 部署步骤

### 4.1 步骤一：环境配置

```bash
# 1. 从模板创建环境变量文件
cp .env.example .env

# 2. 编辑 .env 文件 (关键配置)
vim .env
```

**必须修改的配置项**:

```bash
# ── Webhook 安全密钥 ────────────────────────────────────────────────────────
# Alertmanager 回调验证密钥，必须与 alertmanager.yml 中一致
ALERTMANAGER_WEBHOOK_SECRET=your-secure-random-string-here

# ── NetBox 访问令牌 (可选，仅需同步资产时配置) ─────────────────────────────
# 在 NetBox UI → Admin → API Tokens 中创建
NETBOX_TOKEN=your-netbox-api-token

# ── 数据库密码 (生产环境必须修改) ───────────────────────────────────────────
# 同步修改 docker-compose.yml 中 postgres 环境变量
```

**可选配置项**:

```bash
# 同步间隔 (秒)，默认 300 (5分钟)
NETBOX_SYNC_INTERVAL=300

# 调试模式
DEBUG=false
```

### 4.2 步骤二：同步安全密钥

修改 `configs/alertmanager/alertmanager.yml` 中的 Webhook 密钥，使其与 `.env` 中一致：

```yaml
receivers:
  - name: "fastapi-webhook"
    webhook_configs:
      - url: "http://app:8080/hooks/alertmanager"
        send_resolved: true
        http_config:
          authorization:
            credentials: "your-secure-random-string-here"  # 与 ALERMANAGER_WEBHOOK_SECRET 一致
```

### 4.3 步骤三：预检验证

```bash
# 运行预检脚本
bash deploy.sh
```

预期输出：

```
============================================================
  Unified Monitoring Platform — Pre-flight Check
============================================================

[1/6] Checking prerequisites...
  ✅ Docker 24.0.x
  ✅ Docker Compose available
  ✅ Docker daemon running

[2/6] Checking config files...
  ✅ All 18 required files present

[3/6] Validating config syntax...
  ✅ All YAML/JSON configs valid

[4/6] Checking Python code...
  ✅ All Python files compile OK

[5/6] Checking runbook scripts...
  ✅ Runbook scripts valid

[6/6] Validating Docker Compose config...
  ✅ Docker Compose config valid

============================================================
  Pre-flight checks passed!
============================================================
```

### 4.4 步骤四：拉取镜像

```bash
# 预拉取所有镜像 (避免启动时超时)
docker compose pull

# 预计拉取约 2.5 GB 镜像，根据网络状况需 5-15 分钟
```

**镜像清单**:

| 镜像 | 大小 (约) |
|------|-----------|
| postgres:16-alpine | 80 MB |
| redis:7-alpine | 15 MB |
| netboxcommunity/netbox:v4.1 | 600 MB |
| prom/prometheus:v2.51.0 | 100 MB |
| prom/alertmanager:v0.27.0 | 50 MB |
| grafana/grafana:10.4.1 | 150 MB |
| grafana/loki:3.0.0 | 80 MB |
| grafana/alloy:v1.0.0 | 200 MB |
| prom/node-exporter:v1.7.0 | 10 MB |
| python:3.11-slim (构建基础) | 120 MB |

### 4.5 步骤五：构建并启动

```bash
# 构建 FastAPI 应用镜像 + 启动全部服务
docker compose up -d --build

# 查看启动状态
docker compose ps
```

首次启动需要：
1. 构建 FastAPI 应用镜像（约 1-2 分钟）
2. PostgreSQL 初始化 NetBox 数据库（约 30-60 秒）
3. NetBox 数据库迁移（约 30-60 秒）
4. FastAPI 初始化平台数据库表（约 5 秒）
5. FastAPI 种子 Runbook 数据（约 2 秒）

**预计总启动时间**: 3-5 分钟

### 4.6 步骤六：等待服务就绪

```bash
# 循环检查所有服务状态，直到全部 healthy/running
watch -n 5 'docker compose ps --format "table {{.Name}}\t{{.Status}}\t{{.Ports}}"'

# 或者使用脚本等待
for i in $(seq 1 60); do
    running=$(docker compose ps --status running -q | wc -l)
    total=$(docker compose ps -q | wc -l)
    echo "[$i/60] Running: $running/$total"
    if [ "$running" -eq "$total" ]; then
        echo "All services running!"
        break
    fi
    sleep 5
done
```

### 4.7 步骤七：健康检查

```bash
# 1. FastAPI 健康检查
curl -s http://localhost:8080/health | python3 -m json.tool

# 预期输出:
# {
#     "status": "healthy",
#     "version": "1.0.0",
#     "timestamp": "...",
#     "database": "ok",
#     "redis": "ok"
# }

# 2. Prometheus 状态
curl -s http://localhost:9090/-/healthy
# 预期: Prometheus Server is Healthy.

# 3. Alertmanager 状态
curl -s http://localhost:9093/-/healthy
# 预期: OK

# 4. Grafana 状态
curl -s http://localhost:3000/api/health
# 预期: {"database":"ok","version":"10.4.1"}

# 5. Loki 状态
curl -s http://localhost:3100/ready
# 预期: ready

# 6. NetBox 状态 (可能需要额外等待)
curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/login/
# 预期: 200
```

---

## 5. 服务配置详解

### 5.1 FastAPI 应用

**配置文件**: `.env`

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `DATABASE_URL` | `postgresql+asyncpg://monitor:monitor_pass@postgres:5432/monitor_db` | 数据库连接串 |
| `REDIS_URL` | `redis://redis:6379/0` | Redis 连接串 |
| `NETBOX_URL` | `http://netbox:8080` | NetBox API 地址 |
| `NETBOX_TOKEN` | (空) | NetBox API 令牌 |
| `ALERTMANAGER_WEBHOOK_SECRET` | `webhook-secret-change-me` | Webhook 验证密钥 |
| `NETBOX_SYNC_INTERVAL` | `300` | 资产同步间隔 (秒) |
| `RUNBOOK_SCRIPTS_DIR` | `/app/runbooks` | Runbook 脚本目录 |
| `PROMETHEUS_FILE_SD_DIR` | `/app/configs/prometheus/file_sd` | file_sd 输出目录 |

**API 文档**: `http://<host>:8080/docs` (Swagger UI)

### 5.2 Prometheus

**配置文件**: `configs/prometheus/prometheus.yml`

```yaml
global:
  scrape_interval: 15s        # 抓取间隔
  evaluation_interval: 15s    # 规则评估间隔

alerting:
  alertmanagers:
    - static_configs:
        - targets: ["alertmanager:9093"]

rule_files:
  - "/etc/prometheus/rules/*.yml"

scrape_configs:
  - job_name: "prometheus"
    static_configs:
      - targets: ["localhost:9090"]

  - job_name: "node"
    file_sd_configs:
      - files:
          - "/etc/prometheus/file_sd/*.json"
        refresh_interval: 30s
```

**告警规则**: `configs/prometheus/rules/host_alerts.yml`

| 触发条件 | 告警名称 | 级别 | 持续时间 |
|----------|----------|------|----------|
| `up == 0` | InstanceDown | critical | 2m |
| CPU > 85% | HighCpuUsage | warning | 5m |
| 内存 > 90% | HighMemoryUsage | warning | 5m |
| 磁盘 > 85% | DiskSpaceLow | warning | 5m |
| 磁盘 24h 内将满 | DiskWillFillIn24Hours | warning | 30m |
| node_exporter 不可达 | NodeExporterDown | critical | 2m |
| 15min 负载 > 2/core | HighLoadAverage | warning | 10m |
| 僵尸进程 > 10 | ZombieProcesses | warning | 5m |

**动态目标发现**: FastAPI 根据 NetBox 资产自动生成 `configs/prometheus/file_sd/netbox_targets.json`

### 5.3 Alertmanager

**配置文件**: `configs/alertmanager/alertmanager.yml`

**路由规则**:

```yaml
route:
  receiver: "default"
  group_by: ["alertname", "site", "service", "device"]
  group_wait: 30s          # 等待同组告警聚合
  group_interval: 5m       # 同组新告警间隔
  repeat_interval: 4h      # 重复通知间隔
  routes:
    - match: {severity: critical}
      receiver: "fastapi-webhook"
      continue: true        # critical 同时发送到 default + fastapi-webhook
    - match: {severity: warning}
      receiver: "fastapi-webhook"
```

**抑制规则**:

| 源告警 | 目标告警 | 抑制条件 | 效果 |
|--------|----------|----------|------|
| InstanceDown | resource 类 | 同 device + site | 节点宕机时不报资源告警 |
| critical | warning | 同 alertname + device | 高级别抑制低级别 |

### 5.4 Grafana

**配置文件**: `configs/grafana/provisioning/`

**数据源** (自动配置):

| 名称 | UID | 类型 | URL |
|------|-----|------|-----|
| Prometheus | prometheus | prometheus | http://prometheus:9090 |
| Loki | loki | loki | http://loki:3100 |

**预置看板** (自动加载):

| 看板 | UID | 内容 |
|------|-----|------|
| Host Overview | host-overview | CPU/内存/磁盘/网络实时监控 |
| Log Overview | log-overview | 日志流量与日志流查询 |
| Alerts & Incidents | alerts-incidents | 告警状态与通知率 |

### 5.5 Loki + Alloy

**Loki 配置**: `configs/loki/loki-config.yml`

- 存储: 本地文件系统 (TSDB 索引)
- 模式: 单进程
- 日志保留: 默认无限制 (生产环境需配置)

**Alloy 配置**: `configs/alloy/alloy-config.river`

采集来源:
- `/var/log/syslog` — 系统日志
- `/var/log/auth.log` — 认证日志
- `/var/log/kern.log` — 内核日志
- systemd journal

标签: `job`, `site`, `device`, `env`

### 5.6 NetBox

**访问**: `http://<host>:8000`  
**默认账号**: `admin` / `admin123`

首次启动后建议：

1. 登录 NetBox
2. 进入 Admin → Customization → Custom Fields
3. 添加以下自定义字段（用于资产同步）:

| 字段名 | 类型 | 对象类型 | 默认值 |
|--------|------|----------|--------|
| `monitoring_enabled` | Boolean | dcim.device | true |
| `criticality` | Selection (P1/P2/P3) | dcim.device | P3 |
| `owner_team` | Text | dcim.device | — |
| `service_name` | Text | dcim.device | — |
| `env` | Selection (lab/test/prod) | dcim.device | lab |
| `runbook_id` | Text | dcim.device | — |

4. 创建 Site、Rack、Device 等基础资产
5. 触发同步: `curl -X POST http://localhost:8080/assets/sync`

---

## 6. 验证与测试

### 6.1 端到端功能验证

#### 步骤 1: 验证资产同步

```bash
# 手动触发资产同步
curl -X POST http://localhost:8080/assets/sync

# 查看资产列表
curl http://localhost:8080/assets | python3 -m json.tool

# 生成 file_sd
curl -X POST http://localhost:8080/assets/generate-file-sd
```

#### 步骤 2: 验证 Prometheus 目标发现

```bash
# 查看 Prometheus targets
curl -s http://localhost:9090/api/v1/targets | python3 -m json.tool | head -30

# 查看 file_sd 内容
cat configs/prometheus/file_sd/netbox_targets.json | python3 -m json.tool
```

#### 步骤 3: 验证告警链路

```bash
# 模拟 Alertmanager Webhook 告警
curl -X POST http://localhost:8080/hooks/alertmanager \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer your-secure-random-string-here" \
  -d '{
    "version": "4",
    "status": "firing",
    "alerts": [{
      "status": "firing",
      "labels": {
        "alertname": "TestHighCpu",
        "alert_class": "resource",
        "severity": "warning",
        "device": "test-server-01",
        "site": "lab",
        "rack": "rack-01",
        "service": "web-api"
      },
      "annotations": {
        "summary": "CPU usage above 85%"
      },
      "startsAt": "2026-04-19T06:00:00Z",
      "fingerprint": "test-fp-001"
    }]
  }'
```

预期响应:
```json
{"status": "ok", "processed": 1, "results": [{"fingerprint": "...", "event_name": "TestHighCpu", ...}]}
```

#### 步骤 4: 验证 Incident 创建

```bash
# 查看 Incident 列表
curl http://localhost:8080/incidents | python3 -m json.tool

# 预期看到刚才触发的告警已创建 Incident
# 检查 incident_no 不为 null
```

#### 步骤 5: 验证 Incident 生命周期

```bash
# 获取 Incident ID
INCIDENT_ID=$(curl -s http://localhost:8080/incidents | python3 -c "import sys,json; print(json.load(sys.stdin)['items'][0]['id'])")
echo "Incident ID: $INCIDENT_ID"

# 确认 Incident
curl -X POST "http://localhost:8080/incidents/${INCIDENT_ID}/ack" \
  -H "Content-Type: application/json" \
  -d '{"notes": "已确认，正在处理"}'

# 解决 Incident
curl -X POST "http://localhost:8080/incidents/${INCIDENT_ID}/resolve" \
  -H "Content-Type: application/json" \
  -d '{"notes": "已修复"}'

# 查看详情
curl "http://localhost:8080/incidents/${INCIDENT_ID}" | python3 -m json.tool
```

#### 步骤 6: 验证 Runbook 执行

```bash
# 查看 Runbook 列表
curl http://localhost:8080/runbooks | python3 -m json.tool

# 获取 Diagnostic Collection Runbook ID
RB_ID=$(curl -s http://localhost:8080/runbooks | python3 -c "
import sys,json
rbs = json.load(sys.stdin)['items']
for rb in rbs:
    if rb['name'] == 'Diagnostic Collection':
        print(rb['id'])
        break
")
echo "Runbook ID: $RB_ID"

# 手动执行
curl -X POST "http://localhost:8080/runbooks/${RB_ID}/execute" | python3 -m json.tool

# 查看执行结果
curl "http://localhost:8080/runbooks/${RB_ID}/executions" | python3 -m json.tool
```

#### 步骤 7: 验证 Grafana 看板

1. 打开浏览器访问 `http://<host>:3000`
2. 使用 `admin` / `admin123` 登录
3. 进入 Dashboards → Unified Monitoring
4. 确认三个看板均可加载:
   - **Host Overview**: 应显示 Prometheus 指标图表
   - **Log Overview**: 应显示 Loki 日志流
   - **Alerts & Incidents**: 应显示告警状态

#### 步骤 8: 验证 NetBox 回写

```bash
# 检查 FastAPI 日志中是否有 NetBox Journal 回写记录
docker compose logs app --tail=50 | grep -i journal
```

### 6.2 自动化测试

```bash
# 运行完整集成测试 (使用 SQLite 测试后端，不依赖 Docker)
python3 tests/run_tests.py

# 预期: 73/73 passed, 0 failed
```

---

## 7. 日常运维

### 7.1 服务管理

```bash
# 查看所有服务状态
docker compose ps

# 查看服务日志 (实时)
docker compose logs -f app           # FastAPI
docker compose logs -f prometheus    # Prometheus
docker compose logs -f alertmanager  # Alertmanager
docker compose logs -f grafana       # Grafana

# 重启单个服务
docker compose restart app

# 重建并重启 (代码更新后)
docker compose up -d --build app

# 停止所有服务
docker compose down

# 停止并清除数据卷 (危险!会丢失数据)
docker compose down -v
```

### 7.2 数据备份

```bash
# 备份 PostgreSQL 数据
docker compose exec postgres pg_dumpall -U monitor > backup_$(date +%Y%m%d).sql

# 备份 Prometheus 数据
docker compose exec prometheus tar czf - /prometheus > prometheus_backup_$(date +%Y%m%d).tar.gz

# 备份 Grafana 数据
docker compose exec grafana tar czf - /var/lib/grafana > grafana_backup_$(date +%Y%m%d).tar.gz

# 备份配置文件
tar czf configs_backup_$(date +%Y%m%d).tar.gz configs/ .env
```

### 7.3 数据恢复

```bash
# 恢复 PostgreSQL
docker compose exec -T postgres psql -U monitor < backup_20260419.sql

# 恢复 Prometheus
docker compose exec -T prometheus tar xzf - -C / < prometheus_backup_20260419.tar.gz
docker compose restart prometheus
```

### 7.4 扩容被监控节点

在新节点上部署 node_exporter + Alloy:

**node_exporter (systemd)**:

```bash
# 下载
wget https://github.com/prometheus/node_exporter/releases/download/v1.7.0/node_exporter-1.7.0.linux-amd64.tar.gz
tar xzf node_exporter-*.tar.gz
cp node_exporter-*/node_exporter /usr/local/bin/

# 创建 systemd 服务
cat > /etc/systemd/system/node_exporter.service << 'EOF'
[Unit]
Description=Node Exporter
After=network.target

[Service]
Type=simple
ExecStart=/usr/local/bin/node_exporter --web.listen-address=:9100
Restart=always

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now node_exporter
```

**Alloy**:

```bash
# 安装 Alloy (参考 Grafana 官方文档)
# https://grafana.com/docs/alloy/latest/set-up/install/

# 配置 Alloy 指向控制节点 Loki
cat > /etc/alloy/config.river << 'EOF'
loki.write "default" {
  endpoint {
    url = "http://<控制节点IP>:3100/loki/api/v1/push"
  }
}

loki.source.file "app_logs" {
  targets = [
    {__path__ = "/var/log/syslog", job = "syslog", site = "lab", device = "<设备名>", env = "lab"},
  ]
  forward_to = [loki.write.default.receiver]
}
EOF

systemctl restart alloy
```

**在 NetBox 中添加设备后触发同步**:

```bash
curl -X POST http://<控制节点IP>:8080/assets/sync
curl -X POST http://<控制节点IP>:8080/assets/generate-file-sd
```

### 7.5 添加自定义 Runbook

```bash
# 1. 编写脚本
cat > runbooks/my_custom_runbook.sh << 'SCRIPT'
#!/usr/bin/env bash
set -euo pipefail

echo "=== Custom Runbook ==="
echo "Device: ${DEVICE:-unknown}"
echo "Time: $(date -Iseconds)"

# 你的自动化逻辑
# ...

echo "Done"
exit 0
SCRIPT

chmod +x runbooks/my_custom_runbook.sh

# 2. 注册到系统
curl -X POST http://localhost:8080/runbooks \
  -H "Content-Type: application/json" \
  -d '{
    "name": "My Custom Runbook",
    "description": "自定义运维脚本",
    "trigger_class": "service",
    "script_path": "my_custom_runbook.sh",
    "auto_enabled": false,
    "approval_required": true,
    "cooldown_sec": 300,
    "max_retry": 1,
    "timeout_sec": 120
  }'

# 3. 重建 app 容器使脚本生效
docker compose up -d --build app
```

---

## 8. 故障排查

### 8.1 常见问题

#### Q1: 服务启动后 `docker compose ps` 显示 `Restarting`

```bash
# 查看具体错误日志
docker compose logs --tail=50 <服务名>

# 常见原因:
# - PostgreSQL 未就绪 → 等待更长时间
# - 端口冲突 → 修改 docker-compose.yml 中的端口映射
# - 内存不足 → 增加系统内存或减少服务数
```

#### Q2: FastAPI 健康检查返回 `degraded`

```bash
# 检查 Redis 连接
docker compose exec redis redis-cli ping
# 预期: PONG

# 检查 PostgreSQL 连接
docker compose exec postgres pg_isready -U monitor
# 预期: accepting connections

# 检查网络
docker compose exec app ping postgres
docker compose exec app ping redis
```

#### Q3: Prometheus 没有抓取目标

```bash
# 检查 file_sd 文件
docker compose exec prometheus cat /etc/prometheus/file_sd/netbox_targets.json

# 检查 Prometheus targets 页面
curl http://localhost:9090/api/v1/targets

# 如果 file_sd 为空，手动触发同步
curl -X POST http://localhost:8080/assets/sync
curl -X POST http://localhost:8080/assets/generate-file-sd

# 通知 Prometheus 重新加载
curl -X POST http://localhost:9090/-/reload
```

#### Q4: Alertmanager 未发送 Webhook 到 FastAPI

```bash
# 检查 Alertmanager 配置
docker compose exec alertmanager cat /etc/alertmanager/alertmanager.yml

# 检查 Webhook URL 是否正确 (应为 http://app:8080/hooks/alertmanager)
# 检查密钥是否一致

# 查看 Alertmanager 日志
docker compose logs alertmanager | grep -i webhook

# 手动测试 Webhook 连通性
docker compose exec alertmanager wget -O- http://app:8080/health
```

#### Q5: Incident 的 `incident_no` 为 null

此问题已在 V1.0 中修复。如果从旧版本升级:

```bash
# 确认使用最新代码
git pull

# 重建 FastAPI 镜像
docker compose up -d --build app

# 如果已有数据的 incident_no 为 null，手动修复:
docker compose exec postgres psql -U monitor -d monitor_db -c "
UPDATE incident SET incident_no = sub.rn
FROM (SELECT id, ROW_NUMBER() OVER (ORDER BY first_seen) as rn FROM incident WHERE incident_no IS NULL) sub
WHERE incident.id = sub.id;
"
```

#### Q6: Grafana 看板显示 "No data"

```bash
# 检查 Prometheus 是否有数据
curl -s 'http://localhost:9090/api/v1/query?query=up' | python3 -m json.tool

# 检查数据源配置
docker compose exec grafana cat /etc/grafana/provisioning/datasources/datasources.yml

# 检查数据源 UID 是否匹配 (应为 prometheus / loki)
curl -s -u admin:admin123 http://localhost:3000/api/datasources | python3 -m json.tool

# 如果 UID 不匹配，重启 Grafana 让 provisioning 重新生效
docker compose restart grafana
```

#### Q7: Loki 日志写入失败

```bash
# 检查 Loki 日志
docker compose logs loki --tail=50

# 检查 Alloy 到 Loki 的连通性
docker compose exec alloy wget -O- http://loki:3100/ready

# 检查 Loki 标签限制
curl -s http://localhost:3100/loki/api/v1/labels | python3 -m json.tool
```

### 8.2 日志位置

| 组件 | 日志查看命令 |
|------|-------------|
| FastAPI | `docker compose logs -f app` |
| NetBox | `docker compose logs -f netbox` |
| Prometheus | `docker compose logs -f prometheus` |
| Alertmanager | `docker compose logs -f alertmanager` |
| Grafana | `docker compose logs -f grafana` |
| Loki | `docker compose logs -f loki` |
| Alloy | `docker compose logs -f alloy` |
| PostgreSQL | `docker compose logs -f postgres` |
| Redis | `docker compose logs -f redis` |

### 8.3 健康检查命令汇总

```bash
#!/usr/bin/env bash
# health_check.sh — 快速检查所有服务健康状态

echo "=== Service Health Check ==="

check() {
    local name=$1
    local url=$2
    local code=$(curl -s -o /dev/null -w "%{http_code}" "$url" 2>/dev/null)
    if [ "$code" = "200" ]; then
        echo "✅ $name ($code)"
    else
        echo "❌ $name ($code)"
    fi
}

check "FastAPI"       "http://localhost:8080/health"
check "Prometheus"    "http://localhost:9090/-/healthy"
check "Alertmanager"  "http://localhost:9093/-/healthy"
check "Grafana"       "http://localhost:3000/api/health"
check "Loki"          "http://localhost:3100/ready"
check "NetBox"        "http://localhost:8000/login/"
check "node-exporter" "http://localhost:9100/metrics"

echo ""
echo "=== Docker Compose Status ==="
docker compose ps --format "table {{.Name}}\t{{.Status}}\t{{.Ports}}"
```

---

## 9. 安全加固

### 9.1 必须执行的安全措施

#### 修改默认密码

```bash
# 1. 修改 .env 中的 webhook 密钥
ALERTMANAGER_WEBHOOK_SECRET=$(openssl rand -hex 32)

# 2. 同步修改 alertmanager.yml 中的 credentials
# 3. 修改 NetBox 管理员密码
docker compose exec netbox python manage.py changepassword admin

# 4. 修改 Grafana 管理员密码
#    登录 http://localhost:3000 → Admin → Change Password
```

#### 限制网络访问

```bash
# 使用 iptables 限制仅允许特定 IP 访问敏感端口
# 仅允许 192.168.1.0/24 网段访问

# Prometheus
iptables -A INPUT -p tcp --dport 9090 -s 192.168.1.0/24 -j ACCEPT
iptables -A INPUT -p tcp --dport 9090 -j DROP

# Alertmanager
iptables -A INPUT -p tcp --dport 9093 -s 192.168.1.0/24 -j ACCEPT
iptables -A INPUT -p tcp --dport 9093 -j DROP
```

#### 修改 docker-compose.yml 端口绑定

将 `0.0.0.0:port` 改为 `127.0.0.1:port` 仅本地访问:

```yaml
# 仅本地访问 Prometheus
prometheus:
  ports:
    - "127.0.0.1:9090:9090"

# 仅本地访问 Alertmanager
alertmanager:
  ports:
    - "127.0.0.1:9093:9093"
```

### 9.2 推荐的安全措施

- 使用 Docker secrets 或 Vault 管理敏感凭证
- 为 Grafana 启用 HTTPS (反向代理 + 证书)
- 定期更新镜像版本 (安全补丁)
- 启用 Loki 日志保留策略 (避免磁盘耗尽)
- 限制 Runbook 脚本的执行权限 (最小权限原则)
- 审计所有 API 调用 (FastAPI 访问日志)

---

## 10. 附录

### 10.1 API 接口速查表

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/` | 服务信息 |
| GET | `/health` | 健康检查 |
| GET | `/docs` | Swagger UI |
| **Webhook** | | |
| POST | `/hooks/alertmanager` | Alertmanager 回调 |
| POST | `/hooks/netbox/event` | NetBox 事件回调 |
| **Incidents** | | |
| GET | `/incidents` | 列表 (分页: `?page=1&page_size=20&status=open&severity=critical`) |
| GET | `/incidents/{id}` | 详情 (含关联事件) |
| POST | `/incidents/{id}/ack` | 确认 |
| POST | `/incidents/{id}/resolve` | 关闭 |
| **Runbooks** | | |
| GET | `/runbooks` | 列表 |
| POST | `/runbooks` | 创建 |
| GET | `/runbooks/{id}` | 详情 |
| POST | `/runbooks/{id}/execute` | 手动执行 |
| GET | `/runbooks/{id}/executions` | 执行历史 |
| **Assets** | | |
| GET | `/assets` | 资产列表 (筛选: `?site=lab&rack=rack-01&env=lab`) |
| POST | `/assets/sync` | 触发 NetBox 同步 |
| POST | `/assets/generate-file-sd` | 重新生成 file_sd |
| **Discovery** | | |
| GET | `/discovery/prometheus/targets` | HTTP SD 目标 (Phase 2) |

### 10.2 标签规范速查

| 标签 | 来源 | 取值范围 | 用途 |
|------|------|----------|------|
| `site` | NetBox | 字符串 | 站点过滤、告警路由 |
| `rack` | NetBox | 字符串 | 机柜聚合 |
| `device` | NetBox | 字符串 | 设备定位、Incident 聚合 |
| `service` | NetBox 自定义字段 | 字符串 | 服务看板、告警分组 |
| `env` | NetBox 自定义字段 | lab/test/prod | 环境区分 |
| `owner` | NetBox 自定义字段 | 字符串 | 责任域通知 |
| `criticality` | NetBox 自定义字段 | P1/P2/P3 | 优先级 |
| `alert_class` | 告警规则 | resource/availability/service | 治理分层 |

### 10.3 数据库表速查

| 表 | 用途 | 关键查询 |
|----|------|----------|
| `asset_cache` | NetBox 设备缓存 | `SELECT * FROM asset_cache WHERE monitoring_enabled = true` |
| `topology_edge` | 网络拓扑 | `SELECT * FROM topology_edge WHERE src_ci = '设备名'` |
| `raw_alert` | 原始告警 | `SELECT * FROM raw_alert ORDER BY received_at DESC LIMIT 10` |
| `normalized_event` | 标准化事件 | `SELECT * FROM normalized_event WHERE status = 'firing'` |
| `incident` | 故障实体 | `SELECT * FROM incident WHERE status = 'open' ORDER BY severity` |
| `incident_event_map` | Incident-事件关联 | `SELECT * FROM incident_event_map WHERE incident_id = '...'` |
| `runbook` | Runbook 配置 | `SELECT * FROM runbook WHERE is_active = true` |
| `runbook_execution` | 执行记录 | `SELECT * FROM runbook_execution ORDER BY started_at DESC LIMIT 10` |

### 10.4 配置文件清单

| 文件 | 用途 | 修改频率 |
|------|------|----------|
| `.env` | 环境变量 | 首次部署 + 变更时 |
| `docker-compose.yml` | 服务编排 | 架构调整时 |
| `configs/prometheus/prometheus.yml` | Prometheus 主配置 | 偶尔 |
| `configs/prometheus/rules/host_alerts.yml` | 告警规则 | 经常 |
| `configs/alertmanager/alertmanager.yml` | 告警治理 | 偶尔 |
| `configs/grafana/provisioning/datasources/datasources.yml` | 数据源 | 首次部署后不改 |
| `configs/grafana/dashboards/*.json` | 看板定义 | 经常 |
| `configs/loki/loki-config.yml` | Loki 配置 | 偶尔 |
| `configs/alloy/alloy-config.river` | 日志采集 | 新增节点时 |

### 10.5 版本兼容矩阵

| 组件 | 版本 | NetBox API | Prometheus API |
|------|------|------------|----------------|
| NetBox v4.1 | ✅ | /api/v2 | — |
| Prometheus v2.51.0 | ✅ | — | /api/v1 |
| Alertmanager v0.27.0 | ✅ | — | /api/v2 |
| Grafana 10.4.1 | ✅ | — | — |
| Loki 3.0.0 | ✅ | — | — |

---

> **文档维护**: 本文档随系统版本同步更新。  
> **最后更新**: 2026-04-19  
> **反馈渠道**: 如发现文档错误或遗漏，请提交 Issue。
