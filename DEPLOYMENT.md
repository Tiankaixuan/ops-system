# 统一监控与告警治理平台 — 部署文档 (Windows)

> **版本**: V1.1  
> **日期**: 2026-04-19  
> **运行环境**: Windows 10/11 + Docker Desktop  
> **项目路径**: `D:\unified-monitoring-platform`  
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
                        │            Windows Host (Docker Desktop + WSL2)          │
                        │                                                          │
  ┌─────────┐           │  ┌──────────┐   ┌────────────┐   ┌──────────────────┐   │
  │ NetBox  │◄──────────┼──│  FastAPI  │──▶│ Prometheus │──▶│  Alertmanager    │   │
  │ :8000   │           │  │  :8080    │   │  :9090     │   │  :9093           │   │
  └────┬────┘           │  └─────┬─────┘   └────────────┘   └────────┬─────────┘   │
       │                │        │                                     │             │
  ┌────▼────┐           │  ┌─────▼─────┐    ┌────────────┐            │             │
  │PostgreSQL│          │  │   Redis    │    │   Grafana  │            │             │
  │ :5432   │           │  │  :6379     │    │  :3000     │            │             │
  └─────────┘           │  └───────────┘    └─────┬──────┘            │             │
                        │                         │                   │             │
                        │                   ┌─────▼──────┐           │             │
                        │                   │ Loki + Alloy│          │             │
                        │                   │ :3100/:12345│          │             │
                        │                   └────────────┘          │             │
                        └──────────────────────────────────────────────────────────┘
```

### 1.2 服务清单

| 服务 | 端口 | 访问地址 | 用途 |
|------|------|----------|------|
| FastAPI (app) | 8080 | http://localhost:8080/docs | 业务API + Swagger文档 |
| NetBox | 8000 | http://localhost:8000 | 资产管理CMDB |
| Prometheus | 9090 | http://localhost:9090 | 指标采集与规则 |
| Alertmanager | 9093 | http://localhost:9093 | 告警治理 |
| Grafana | 3000 | http://localhost:3000 | 统一看板 |
| Loki | 3100 | http://localhost:3100 | 日志存储 |
| Alloy | 12345 | http://localhost:12345 | 日志采集 |
| PostgreSQL | 5432 | (仅内部) | 数据库 |
| Redis | 6379 | (仅内部) | 缓存 |
| node-exporter | 9100 | http://localhost:9100 | 主机指标 |

### 1.3 数据流向

```
NetBox ──(REST API)──▶ FastAPI ──(file_sd)──▶ Prometheus ──(rules)──▶ Alertmanager
                         │                                            │
                         │         ◀── Webhook ───────────────────────┘
                         ▼
                    raw_alert ──▶ normalized_event ──▶ Incident ──▶ Runbook
```

---

## 2. 环境要求

### 2.1 硬件要求

| 资源 | 最低配置 | 推荐配置 |
|------|----------|----------|
| CPU | 2 核 | 4 核 |
| 内存 | 4 GB | 8 GB |
| 磁盘 | 20 GB | 50 GB SSD |

### 2.2 软件要求

| 软件 | 最低版本 | 说明 |
|------|----------|------|
| Windows | 10 21H2+ 或 11 | 必须支持 WSL2 |
| Docker Desktop | 4.25+ | 启用 WSL2 后端 |
| WSL2 | 内置 | Docker Desktop 依赖 |
| PowerShell | 5.1+ | Windows 自带 |
| Git for Windows | 任意版本 | 可选，用于克隆代码 |

### 2.3 磁盘空间

| 内容 | 大小 (约) |
|------|-----------|
| Docker 镜像 | 2.5 GB |
| Docker 数据卷 | 1-5 GB (随数据增长) |
| 项目代码 | 1 MB |
| **合计** | **约 5-10 GB** |

---

## 3. 前置准备

### 3.1 安装 Docker Desktop

#### 步骤 1: 启用 WSL2

以 **管理员身份** 打开 PowerShell，执行：

```powershell
# 启用 WSL 功能
wsl --install

# 重启电脑（必须）
shutdown /r /t 0
```

重启后，WSL 会自动安装 Ubuntu。设置 Linux 用户名和密码。

验证 WSL2：

```powershell
wsl --list --verbose
# 预期输出:
#   NAME      STATE           VERSION
# * Ubuntu    Running         2
```

#### 步骤 2: 下载安装 Docker Desktop

1. 访问 https://www.docker.com/products/docker-desktop/
2. 下载 Docker Desktop for Windows
3. 运行安装程序
4. **安装过程中勾选** "Use WSL 2 instead of Hyper-V"
5. 安装完成后重启电脑

#### 步骤 3: 配置 Docker Desktop

1. 启动 Docker Desktop
2. 点击齿轮图标 (Settings)
3. **General** → 确认勾选 "Use the WSL 2 based engine"
4. **Resources** → WSL Integration → 启用 Ubuntu
5. **Resources** → Advanced → 内存分配至少 4 GB (推荐 6 GB)
6. 点击 Apply & Restart

#### 步骤 4: 验证安装

打开 PowerShell：

```powershell
docker --version
# Docker version 24.x.x, build xxxxx

docker compose version
# Docker Compose version v2.x.x

docker run --rm hello-world
# Hello from Docker!
```

看到 "Hello from Docker!" 即表示安装成功。

### 3.2 项目目录确认

确认项目文件位于 `D:\unified-monitoring-platform`：

```powershell
dir D:\unified-monitoring-platform
```

应看到以下文件和目录：

```
D:\unified-monitoring-platform\
├── app\                  # FastAPI 应用代码
├── configs\              # 各组件配置
│   ├── alertmanager\
│   ├── alloy\
│   ├── grafana\
│   ├── loki\
│   └── prometheus\
├── runbooks\             # 自动化脚本
├── tests\                # 测试代码
├── docker-compose.yml    # 服务编排
├── Dockerfile            # FastAPI 镜像
├── deploy.sh             # 部署脚本 (Linux)
├── .env.example          # 环境变量模板
├── README.md
├── DEPLOYMENT.md
├── QUICKSTART.md
└── DESIGN.md
```

---

## 4. 部署步骤

### 4.1 步骤一：环境配置

打开 **PowerShell**，执行：

```powershell
# 进入项目目录
cd D:\unified-monitoring-platform

# 复制环境变量模板
copy .env.example .env
```

用记事本或 VS Code 编辑 `.env`：

```powershell
notepad .env
```

**必须修改的配置**：

```bash
# Webhook 安全密钥 — 必须修改，用于 Alertmanager 回调验证
ALERTMANAGER_WEBHOOK_SECRET=your-secure-random-string-here

# NetBox API 令牌 — 需要资产同步时配置
# 在 NetBox → Admin → API Tokens 中创建
NETBOX_TOKEN=
```

> 💡 生成随机密钥的 PowerShell 命令：
> ```powershell
> -join ((65..90) + (97..122) + (48..57) | Get-Random -Count 32 | % {[char]$_})
> ```

### 4.2 步骤二：同步 Alertmanager 密钥

编辑 `configs\alertmanager\alertmanager.yml`，将 Webhook 密钥与 `.env` 中保持一致：

```powershell
notepad D:\unified-monitoring-platform\configs\alertmanager\alertmanager.yml
```

找到以下配置段，替换 `credentials` 值：

```yaml
receivers:
  - name: "fastapi-webhook"
    webhook_configs:
      - url: "http://app:8080/hooks/alertmanager"
        send_resolved: true
        http_config:
          authorization:
            credentials: "your-secure-random-string-here"  # 与 .env 中一致
```

### 4.3 步骤三：拉取 Docker 镜像

```powershell
cd D:\unified-monitoring-platform

# 拉取所有依赖镜像 (约 2.5 GB，首次需 5-15 分钟)
docker compose pull
```

拉取过程中会显示进度：

```
[+] Pulling 10/10
 ✔ postgres Pulled
 ✔ redis Pulled
 ✔ netbox Pulled
 ✔ prometheus Pulled
 ✔ alertmanager Pulled
 ✔ grafana Pulled
 ✔ loki Pulled
 ✔ alloy Pulled
 ✔ node-exporter Pulled
```

### 4.4 步骤四：构建并启动

```powershell
# 构建 FastAPI 镜像 + 启动全部服务
docker compose up -d --build
```

首次启动需要：
1. 构建 FastAPI 镜像（约 1-2 分钟）
2. PostgreSQL 初始化（约 30 秒）
3. NetBox 数据库迁移（约 60 秒）
4. FastAPI 建表 + 种子数据（约 5 秒）

**预计总启动时间**: 3-5 分钟

### 4.5 步骤五：等待服务就绪

```powershell
# 查看服务状态
docker compose ps
```

等待所有服务状态变为 `Up`：

```
NAME                STATUS              PORTS
app                 Up                  0.0.0.0:8080->8080/tcp
alertmanager        Up                  0.0.0.0:9093->9093/tcp
alloy               Up                  0.0.0.0:12345->12345/tcp
grafana             Up                  0.0.0.0:3000->3000/tcp
loki                Up                  0.0.0.0:3100->3100/tcp
netbox              Up                  0.0.0.0:8000->8080/tcp
node-exporter       Up                  0.0.0.0:9100->9100/tcp
postgres            Up                  5432/tcp
prometheus          Up                  0.0.0.0:9090->9090/tcp
redis               Up                  6379/tcp
```

> ⚠️ 如果某些服务显示 `Restarting`，请等待 1-2 分钟。PostgreSQL 和 NetBox 需要较长时间初始化。

### 4.6 步骤六：健康检查

```powershell
# FastAPI 健康检查
curl http://localhost:8080/health
```

预期输出：
```json
{
  "status": "healthy",
  "version": "1.0.0",
  "timestamp": "2026-04-19T06:...",
  "database": "ok",
  "redis": "ok"
}
```

逐个检查各服务：

```powershell
# Prometheus
curl http://localhost:9090/-/healthy
# 预期: Prometheus Server is Healthy.

# Alertmanager
curl http://localhost:9093/-/healthy
# 预期: OK

# Grafana
curl http://localhost:3000/api/health
# 预期: {"database":"ok","version":"10.4.1"}

# Loki
curl http://localhost:3100/ready
# 预期: ready
```

> 💡 如果 `curl` 命令不可用，可以在浏览器中直接访问上述地址。

---

## 5. 服务配置详解

### 5.1 访问各服务

部署成功后，在浏览器中访问：

| 服务 | 地址 | 默认账号 | 用途 |
|------|------|----------|------|
| **FastAPI Swagger** | http://localhost:8080/docs | — | API 文档与测试 |
| **Grafana** | http://localhost:3000 | admin / admin123 | 监控看板 |
| **Prometheus** | http://localhost:9090 | — | 指标查询 |
| **Alertmanager** | http://localhost:9093 | — | 告警管理 |
| **NetBox** | http://localhost:8000 | admin / admin123 | 资产管理 |

### 5.2 首次登录 NetBox

1. 打开 http://localhost:8000
2. 使用 `admin` / `admin123` 登录
3. 进入 **Admin → Customization → Custom Fields**
4. 为 `dcim.device` 添加以下自定义字段：

| 字段名 | 类型 | 默认值 |
|--------|------|--------|
| `monitoring_enabled` | Boolean | true |
| `criticality` | Selection: P1, P2, P3 | P3 |
| `owner_team` | Text | (空) |
| `service_name` | Text | (空) |
| `env` | Selection: lab, test, prod | lab |
| `runbook_id` | Text | (空) |

5. 进入 **Organization → Sites**，创建一个 Site（如 "lab"）
6. 进入 **Devices → Devices**，添加设备
7. 触发资产同步：
   ```powershell
   curl -X POST http://localhost:8080/assets/sync
   ```

### 5.3 Grafana 预置看板

登录 Grafana 后，在 **Dashboards → Unified Monitoring** 下可看到三个预置看板：

1. **Host Overview** — CPU、内存、磁盘、网络实时监控
2. **Log Overview** — 日志流量与日志流查询
3. **Alerts & Incidents** — 告警状态与通知率

### 5.4 告警规则

系统预置 8 条告警规则 (`configs\prometheus\rules\host_alerts.yml`)：

| 告警名称 | 触发条件 | 级别 | 持续时间 |
|----------|----------|------|----------|
| InstanceDown | 实例不可达 | critical | 2 分钟 |
| HighCpuUsage | CPU > 85% | warning | 5 分钟 |
| HighMemoryUsage | 内存 > 90% | warning | 5 分钟 |
| DiskSpaceLow | 磁盘 > 85% | warning | 5 分钟 |
| DiskWillFillIn24Hours | 磁盘 24h 内将满 | warning | 30 分钟 |
| NodeExporterDown | node_exporter 不可达 | critical | 2 分钟 |
| HighLoadAverage | 负载 > 2/core | warning | 10 分钟 |
| ZombieProcesses | 僵尸进程 > 10 | warning | 5 分钟 |

### 5.5 预置 Runbook

| 名称 | 用途 | 自动执行 | 需审批 |
|------|------|----------|--------|
| Service Restart | 重启 systemd 服务 | ❌ | ✅ |
| Diagnostic Collection | 收集系统诊断信息 | ✅ | ❌ |
| Log Cleanup | 清理旧日志释放空间 | ❌ | ✅ |

---

## 6. 验证与测试

### 6.1 端到端功能验证

#### 验证 1: 触发告警并查看 Incident

用 PowerShell 发送模拟告警：

```powershell
$secret = "your-secure-random-string-here"

$body = @{
    version = "4"
    status = "firing"
    alerts = @(
        @{
            status = "firing"
            labels = @{
                alertname = "TestHighCpu"
                alert_class = "resource"
                severity = "warning"
                device = "test-server-01"
                site = "lab"
                rack = "rack-01"
                service = "web-api"
            }
            annotations = @{
                summary = "CPU usage above 85%"
            }
            startsAt = "2026-04-19T06:00:00Z"
            fingerprint = "test-fp-001"
        }
    )
} | ConvertTo-Json -Depth 10

curl -X POST http://localhost:8080/hooks/alertmanager `
  -H "Content-Type: application/json" `
  -H "Authorization: Bearer $secret" `
  -d $body
```

预期响应：
```json
{"status":"ok","processed":1,"results":[{"fingerprint":"...","event_name":"TestHighCpu",...}]}
```

#### 验证 2: 查看生成的 Incident

```powershell
curl http://localhost:8080/incidents
```

或在浏览器打开 http://localhost:8080/docs，展开 `GET /incidents` 点击 Try it out。

#### 验证 3: 确认并解决 Incident

```powershell
# 获取 Incident ID
$inc = curl http://localhost:8080/incidents | ConvertFrom-Json
$incId = $inc.items[0].id

# 确认
curl -X POST "http://localhost:8080/incidents/$incId/ack" `
  -H "Content-Type: application/json" `
  -d '{"notes": "已确认"}'

# 解决
curl -X POST "http://localhost:8080/incidents/$incId/resolve" `
  -H "Content-Type: application/json" `
  -d '{"notes": "已修复"}'
```

#### 验证 4: 执行 Runbook

```powershell
# 获取 Diagnostic Collection Runbook ID
$rbs = curl http://localhost:8080/runbooks | ConvertFrom-Json
$rbId = ($rbs.items | Where-Object { $_.name -eq "Diagnostic Collection" }).id

# 执行
curl -X POST "http://localhost:8080/runbooks/$rbId/execute" | ConvertFrom-Json

# 查看执行结果
curl "http://localhost:8080/runbooks/$rbId/executions" | ConvertFrom-Json
```

#### 验证 5: 查看 Grafana 眺板

1. 打开 http://localhost:3000
2. 登录 `admin` / `admin123`
3. 左侧菜单 → Dashboards → Unified Monitoring
4. 分别查看 Host Overview、Log Overview、Alerts & Incidents

### 6.2 API 文档

在浏览器打开 http://localhost:8080/docs，可看到完整的 Swagger UI，支持在线测试所有 25 个 API 端点。

---

## 7. 日常运维

### 7.1 服务管理命令

打开 PowerShell，进入项目目录执行：

```powershell
cd D:\unified-monitoring-platform

# 查看所有服务状态
docker compose ps

# 查看某服务日志 (实时跟踪)
docker compose logs -f app
docker compose logs -f prometheus
docker compose logs -f grafana

# 查看最近 100 行日志
docker compose logs --tail=100 app

# 重启单个服务
docker compose restart app

# 代码更新后重新构建
docker compose up -d --build app

# 停止所有服务
docker compose down

# 停止并删除数据卷 (⚠️ 会丢失所有数据)
docker compose down -v
```

### 7.2 开机自启动

Docker Desktop 启动后，容器会自动恢复（`restart: unless-stopped`）。

设置 Docker Desktop 开机自启：
1. 右键 Docker Desktop 系统托盘图标
2. Settings → General
3. 勾选 "Start Docker Desktop when you sign in"

### 7.3 数据备份

```powershell
# 备份 PostgreSQL 数据库
docker compose exec postgres pg_dumpall -U monitor > D:\backup_pg_$(Get-Date -Format 'yyyyMMdd').sql

# 备份配置文件
Compress-Archive -Path D:\unified-monitoring-platform\configs, D:\unified-monitoring-platform\.env `
  -DestinationPath D:\backup_configs_$(Get-Date -Format 'yyyyMMdd').zip

# 备份 Grafana 数据
docker compose exec grafana tar czf - /var/lib/grafana > D:\backup_grafana_$(Get-Date -Format 'yyyyMMdd').tar.gz
```

### 7.4 数据恢复

```powershell
# 恢复 PostgreSQL
Get-Content D:\backup_pg_20260419.sql | docker compose exec -T postgres psql -U monitor
```

### 7.5 扩容被监控节点

在新的 Linux 服务器上：

**1. 安装 node_exporter**

```bash
wget https://github.com/prometheus/node_exporter/releases/download/v1.7.0/node_exporter-1.7.0.linux-amd64.tar.gz
tar xzf node_exporter-*.tar.gz
sudo cp node_exporter-*/node_exporter /usr/local/bin/

# 创建 systemd 服务
sudo tee /etc/systemd/system/node_exporter.service > /dev/null << 'EOF'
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

sudo systemctl daemon-reload
sudo systemctl enable --now node_exporter
```

**2. 在 NetBox 中添加设备**

1. 登录 http://localhost:8000
2. 添加 Site、Rack、Device
3. 填写 primary_ip 和自定义字段

**3. 触发同步**

```powershell
curl -X POST http://localhost:8080/assets/sync
curl -X POST http://localhost:8080/assets/generate-file-sd
```

### 7.6 修改端口

如果本地端口冲突，编辑 `docker-compose.yml` 修改端口映射：

```yaml
services:
  app:
    ports:
      - "8888:8080"     # 改为 8888

  grafana:
    ports:
      - "3333:3000"     # 改为 3333

  prometheus:
    ports:
      - "9999:9090"     # 改为 9999
```

然后重启：

```powershell
docker compose up -d
```

---

## 8. 故障排查

### 8.1 常见问题

#### Q1: Docker Desktop 启动失败

```
解决步骤：
1. 确认已启用 WSL2: wsl --list --verbose
2. 确认 BIOS 已启用虚拟化 (VT-x/AMD-V)
3. 关闭 Hyper-V: dism.exe /Online /Disable-Feature:Microsoft-Hyper-V
4. 重启电脑
5. 如仍有问题，重装 Docker Desktop
```

#### Q2: 容器反复 Restarting

```powershell
# 查看具体错误
docker compose logs --tail=50 <服务名>

# 常见原因：
# - 内存不足 → Docker Desktop Settings → Resources → 增加内存到 6GB+
# - 端口被占用 → netstat -ano | findstr ":8080" 查看占用进程
# - PostgreSQL 未就绪 → 等待更长时间，或 docker compose restart netbox
```

#### Q3: 端口被占用

```powershell
# 查看端口占用
netstat -ano | findstr ":8080"
netstat -ano | findstr ":3000"
netstat -ano | findstr ":9090"

# 找到 PID 后，查看是哪个进程
tasklist /FI "PID eq <PID号>"

# 如果是 WSL 相关进程，重启 WSL
wsl --shutdown
```

#### Q4: FastAPI 健康检查返回 `degraded`

```powershell
# 检查 Redis
docker compose exec redis redis-cli ping
# 预期: PONG

# 检查 PostgreSQL
docker compose exec postgres pg_isready -U monitor
# 预期: accepting connections

# 重启 app
docker compose restart app
```

#### Q5: Prometheus 没有监控目标

```powershell
# 查看 file_sd 内容
docker compose exec prometheus cat /etc/prometheus/file_sd/netbox_targets.json

# 如果为空，手动触发同步
curl -X POST http://localhost:8080/assets/sync
curl -X POST http://localhost:8080/assets/generate-file-sd

# 重载 Prometheus
curl -X POST http://localhost:9090/-/reload
```

#### Q6: Grafana 看板显示 "No data"

```powershell
# 检查 Prometheus 是否有数据
curl "http://localhost:9090/api/v1/query?query=up"

# 检查数据源 UID
curl -u admin:admin123 http://localhost:3000/api/datasources
# 确认 UID 分别为 "prometheus" 和 "loki"

# 重启 Grafana
docker compose restart grafana
```

#### Q7: Loki 日志采集失败

```powershell
# 检查 Loki 状态
curl http://localhost:3100/ready

# 检查 Alloy
docker compose logs --tail=50 alloy

# Windows 下 Alloy 无法读取 /var/log
# 这是正常的 — Windows 宿主机日志路径不同
# Alloy 在 Linux 被监控节点上才能采集系统日志
```

#### Q8: WSL2 与 Windows 跨文件系统性能差

```powersolution
# 如果项目在 D:\ 而 Docker 在 WSL2 中运行，可能存在性能问题
# 建议：将项目放在 WSL 文件系统中

# 在 WSL 中访问 Windows 文件
wsl
cd /mnt/d/unified-monitoring-platform

# 或将项目复制到 WSL 文件系统
cp -r /mnt/d/unified-monitoring-platform ~/ops-system
cd ~/ops-system
docker compose up -d --build
```

### 8.2 日志查看

```powershell
# 查看所有服务日志
docker compose logs

# 实时跟踪某个服务
docker compose logs -f app
docker compose logs -f netbox
docker compose logs -f prometheus

# 最近 200 行
docker compose logs --tail=200 app

# 带时间戳
docker compose logs -t app
```

### 8.3 一键健康检查脚本

创建 `healthcheck.ps1`：

```powershell
# healthcheck.ps1
Write-Host "=== Service Health Check ===" -ForegroundColor Cyan

function Check-Service {
    param($Name, $Url)
    try {
        $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5
        Write-Host "  ✅ $Name ($($resp.StatusCode))" -ForegroundColor Green
    } catch {
        Write-Host "  ❌ $Name ($($_.Exception.Message))" -ForegroundColor Red
    }
}

Check-Service "FastAPI"      "http://localhost:8080/health"
Check-Service "Prometheus"   "http://localhost:9090/-/healthy"
Check-Service "Alertmanager" "http://localhost:9093/-/healthy"
Check-Service "Grafana"      "http://localhost:3000/api/health"
Check-Service "Loki"         "http://localhost:3100/ready"
Check-Service "NetBox"       "http://localhost:8000/login/"
Check-Service "node-exporter" "http://localhost:9100/metrics"

Write-Host ""
Write-Host "=== Docker Compose Status ===" -ForegroundColor Cyan
docker compose ps
```

运行：

```powershell
.\healthcheck.ps1
```

---

## 9. 安全加固

### 9.1 必须执行

#### 1. 修改默认密码

```powershell
# 修改 .env 中的 webhook 密钥
# 生成随机密钥:
-join ((65..90) + (97..122) + (48..57) | Get-Random -Count 32 | % {[char]$_})

# 同步修改 configs\alertmanager\alertmanager.yml
```

#### 2. 修改 NetBox 管理员密码

登录 http://localhost:8000 → Admin → Change Password

#### 3. 修改 Grafana 管理员密码

登录 http://localhost:3000 → 左下角头像 → Profile → Change Password

### 9.2 推荐执行

#### 限制端口访问范围

编辑 `docker-compose.yml`，将 `0.0.0.0` 改为 `127.0.0.1`：

```yaml
prometheus:
  ports:
    - "127.0.0.1:9090:9090"

alertmanager:
  ports:
    - "127.0.0.1:9093:9093"
```

#### 使用 Windows 防火墙

```powershell
# 仅允许本机访问 Prometheus
New-NetFirewallRule -DisplayName "Block Prometheus External" `
  -Direction Inbound -LocalPort 9090 -Protocol TCP `
  -Action Block -RemoteAddress LocalSubnet

# 仅允许本机访问 Alertmanager
New-NetFirewallRule -DisplayName "Block Alertmanager External" `
  -Direction Inbound -LocalPort 9093 -Protocol TCP `
  -Action Block -RemoteAddress LocalSubnet
```

---

## 10. 附录

### 10.1 API 接口速查表

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/` | 服务信息 |
| GET | `/health` | 健康检查 |
| GET | `/docs` | Swagger UI |
| POST | `/hooks/alertmanager` | Alertmanager 回调 |
| POST | `/hooks/netbox/event` | NetBox 事件回调 |
| GET | `/incidents` | Incident 列表 |
| GET | `/incidents/{id}` | Incident 详情 |
| POST | `/incidents/{id}/ack` | 确认 Incident |
| POST | `/incidents/{id}/resolve` | 关闭 Incident |
| GET | `/runbooks` | Runbook 列表 |
| POST | `/runbooks` | 创建 Runbook |
| GET | `/runbooks/{id}` | Runbook 详情 |
| POST | `/runbooks/{id}/execute` | 执行 Runbook |
| GET | `/runbooks/{id}/executions` | 执行历史 |
| GET | `/assets` | 资产列表 |
| POST | `/assets/sync` | 触发同步 |
| POST | `/assets/generate-file-sd` | 生成 file_sd |
| GET | `/discovery/prometheus/targets` | HTTP SD (预留) |

### 10.2 文件路径对照

| Linux 路径 | Windows 路径 |
|------------|--------------|
| `./docker-compose.yml` | `D:\unified-monitoring-platform\docker-compose.yml` |
| `./configs/prometheus/prometheus.yml` | `D:\unified-monitoring-platform\configs\prometheus\prometheus.yml` |
| `./configs/alertmanager/alertmanager.yml` | `D:\unified-monitoring-platform\configs\alertmanager\alertmanager.yml` |
| `./configs/grafana/provisioning/` | `D:\unified-monitoring-platform\configs\grafana\provisioning\` |
| `./configs/loki/loki-config.yml` | `D:\unified-monitoring-platform\configs\loki\loki-config.yml` |
| `./configs/alloy/alloy-config.river` | `D:\unified-monitoring-platform\configs\alloy\alloy-config.river` |
| `./app/` | `D:\unified-monitoring-platform\app\` |
| `./runbooks/` | `D:\unified-monitoring-platform\runbooks\` |
| `./.env` | `D:\unified-monitoring-platform\.env` |

### 10.3 PowerShell 常用命令速查

```powershell
# Docker
docker compose ps                      # 查看服务状态
docker compose logs -f app            # 查看日志
docker compose restart app            # 重启服务
docker compose down                    # 停止所有
docker compose up -d --build          # 重新构建启动

# HTTP 请求 (PowerShell)
Invoke-WebRequest -Uri http://localhost:8080/health
curl http://localhost:8080/health      # curl 别名

# 端口检查
netstat -ano | findstr ":8080"

# WSL
wsl --list --verbose                   # 查看 WSL 状态
wsl --shutdown                         # 关闭 WSL
```

### 10.4 Docker Desktop 推荐设置

| 设置项 | 推荐值 | 位置 |
|--------|--------|------|
| WSL 2 Backend | ✅ 启用 | Settings → General |
| 内存 | 6 GB+ | Settings → Resources → Advanced |
| CPU | 4 核+ | Settings → Resources → Advanced |
| 磁盘 | 50 GB+ | Settings → Resources → Advanced |
| 文件共享 | D:\ | Settings → Resources → File Sharing |
| 开机自启 | ✅ 启用 | Settings → General |

---

> **文档版本**: V1.1 (Windows 专用)  
> **项目路径**: `D:\unified-monitoring-platform`  
> **最后更新**: 2026-04-19  
> **代码仓库**: https://github.com/Tiankaixuan/ops-system
