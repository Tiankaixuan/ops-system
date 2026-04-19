# Unified Monitoring & Alerting Platform

> 统一监控与告警治理平台 — 方案 A (NetBox + Prometheus + Alertmanager + Grafana + Alloy + Loki + FastAPI)

## 架构概览

```
┌─────────────┐    ┌─────────────┐    ┌──────────────────┐
│   NetBox    │───▶│   FastAPI   │───▶│   Prometheus     │
│ (资产权威源) │    │ (业务中枢)   │    │ (指标采集+规则)  │
└─────────────┘    └──────┬──────┘    └────────┬─────────┘
                          │                     │
                   ┌──────▼──────┐    ┌────────▼─────────┐
                   │  Incident   │    │  Alertmanager    │
                   │   Engine    │    │ (告警治理+通知)   │
                   └──────┬──────┘    └──────────────────┘
                          │
                   ┌──────▼──────┐    ┌──────────────────┐
                   │  Runbook    │    │     Grafana      │
                   │   Engine    │    │ (统一可视化)      │
                   └─────────────┘    └──────────────────┘
                                           │
                                    ┌──────┴──────┐
                              ┌─────▼─────┐ ┌─────▼─────┐
                              │   Loki    │ │   Alloy   │
                              │ (日志存储) │ │ (日志采集) │
                              └───────────┘ └───────────┘
```

## 技术栈

| 组件 | 版本 | 职责 |
|------|------|------|
| NetBox | v4.1 | 资产、IP、机柜、设备与拓扑的权威源 |
| Prometheus | v2.51.0 | 指标抓取、规则评估、目标发现 |
| Alertmanager | v0.27.0 | 告警去重、分组、抑制、静默、路由 |
| Grafana | v10.4.1 | 统一看板、查询、告警运营 |
| Loki | v3.0.0 | 标签化日志存储与查询 |
| Alloy | v1.0.0 | 日志采集与转发 |
| FastAPI | Latest | 资产同步、事件标准化、Incident、Runbook |
| PostgreSQL | v16 | 平台数据库 |
| Redis | v7 | 缓存与消息 |

## 快速启动

> 📖 **详细部署文档**: [DEPLOYMENT.md](DEPLOYMENT.md) | **快速入门**: [QUICKSTART.md](QUICKSTART.md)

### 1. 配置环境

```bash
cp .env.example .env
# 编辑 .env — 至少修改 ALERTMANAGER_WEBHOOK_SECRET
# 同步修改 configs/alertmanager/alertmanager.yml 中的 credentials
```

### 2. 预检 & 启动

```bash
bash deploy.sh              # 预检验证
docker compose up -d --build # 拉取镜像 + 构建 + 启动
```

### 3. 等待就绪 (约3-5分钟)

```bash
docker compose ps
curl -s http://localhost:8080/health | python3 -m json.tool
```

| 服务 | 地址 | 默认账号 |
|------|------|---------|
| FastAPI (业务API) | http://localhost:8080 | — |
| FastAPI 文档 | http://localhost:8080/docs | — |
| Prometheus | http://localhost:9090 | — |
| Alertmanager | http://localhost:9093 | — |
| Grafana | http://localhost:3000 | admin / admin123 |
| NetBox | http://localhost:8000 | admin / admin123 |
| Loki | http://localhost:3100 | — |

### 4. 验证健康状态

```bash
curl http://localhost:8080/health
```

## 核心功能

### 资产同步 (M1-M2)

- 从 NetBox 拉取设备数据并缓存到本地 `asset_cache` 表
- 根据 `monitoring_enabled=True` 的设备自动生成 Prometheus `file_sd` 目标文件
- 标签自动映射: `site`, `rack`, `device`, `service`, `env`, `owner`, `criticality`

```bash
# 手动触发同步
curl -X POST http://localhost:8080/assets/sync

# 重新生成 file_sd
curl -X POST http://localhost:8080/assets/generate-file-sd
```

### 事件接入与标准化 (M4-M5)

- 接收 Alertmanager Webhook → 存入 `raw_alert` 表
- 标准化为统一事件模型 `normalized_event`
- 字段包含: `source`, `event_name`, `severity`, `alert_class`, `device`, `service`, `fingerprint`

### Incident 引擎 (M6)

- **规则 1**: 同设备 + 同告警类型 5 分钟内合并为同一 Incident
- **规则 2**: InstanceDown 抑制同设备资源类告警
- **规则 3**: 同机柜多 critical 事件聚合
- **规则 4**: 近 10 分钟资产变更标记 `change_related`

```bash
# 查看所有 Incident
curl http://localhost:8080/incidents

# 确认 Incident
curl -X POST http://localhost:8080/incidents/{id}/ack -d '{"notes": "investigating"}'

# 关闭 Incident
curl -X POST http://localhost:8080/incidents/{id}/resolve -d '{"notes": "resolved"}'
```

### Runbook 引擎 (M7)

预置 3 个 Runbook:

| Runbook | 触发类 | 自动执行 | 需审批 |
|---------|--------|---------|--------|
| Service Restart | service | ❌ | ✅ |
| Diagnostic Collection | resource | ✅ | ❌ |
| Log Cleanup | resource | ❌ | ✅ |

```bash
# 列出所有 Runbook
curl http://localhost:8080/runbooks

# 手动执行 Runbook
curl -X POST http://localhost:8080/runbooks/{id}/execute?incident_id={inc_id}

# 查看执行历史
curl http://localhost:8080/runbooks/{id}/executions
```

### 告警治理 (M3)

Alertmanager 配置包含:
- **分组**: 按 `alertname + site + service + device`
- **抑制**: InstanceDown 抑制同设备资源类告警
- **路由**: critical → FastAPI + 外部通知; warning → 仅 FastAPI

### Grafana 看板 (M3)

预置 3 个看板:
1. **Host Overview** — CPU/内存/磁盘/网络实时监控
2. **Log Overview** — 日志流量与日志流查询
3. **Alerts & Incidents** — 告警状态与通知率

## API 接口清单

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/` | 服务信息 |
| GET | `/health` | 健康检查 |
| POST | `/hooks/alertmanager` | Alertmanager Webhook |
| POST | `/hooks/netbox/event` | NetBox Event Rules |
| GET | `/incidents` | Incident 列表 (分页+筛选) |
| GET | `/incidents/{id}` | Incident 详情 |
| POST | `/incidents/{id}/ack` | 确认 Incident |
| POST | `/incidents/{id}/resolve` | 关闭 Incident |
| GET | `/runbooks` | Runbook 列表 |
| POST | `/runbooks` | 创建 Runbook |
| GET | `/runbooks/{id}` | Runbook 详情 |
| POST | `/runbooks/{id}/execute` | 执行 Runbook |
| GET | `/runbooks/{id}/executions` | 执行历史 |
| GET | `/assets` | 资产列表 (分页+筛选) |
| POST | `/assets/sync` | 触发 NetBox 同步 |
| POST | `/assets/generate-file-sd` | 生成 file_sd |
| GET | `/discovery/prometheus/targets` | HTTP SD 目标 (Phase 2) |

## 数据库表

| 表名 | 用途 |
|------|------|
| `asset_cache` | NetBox 设备缓存 |
| `topology_edge` | 网络拓扑边关系 |
| `raw_alert` | 原始告警载荷 |
| `normalized_event` | 标准化事件模型 |
| `incident` | 故障实体 |
| `incident_event_map` | Incident ↔ Event 映射 |
| `runbook` | Runbook 元数据 |
| `runbook_execution` | 执行历史与结果 |

## 标签规范

所有指标和日志统一使用以下低基数标签:

| 标签 | 来源 | 说明 |
|------|------|------|
| `site` | NetBox | 站点 |
| `rack` | NetBox | 机柜 |
| `device` | NetBox | 设备名 |
| `service` | NetBox | 服务名 |
| `env` | NetBox 自定义字段 | lab/test/prod |
| `owner` | NetBox 自定义字段 | 负责团队 |
| `criticality` | NetBox 自定义字段 | P1/P2/P3 |
| `alert_class` | 规则 | resource/availability/service |

## 项目结构

```
unified-monitoring-platform/
├── docker-compose.yml          # 服务编排
├── Dockerfile                  # FastAPI 应用镜像
├── .env.example                # 环境变量模板
├── README.md
├── app/
│   ├── requirements.txt
│   └── app/
│       ├── main.py             # 应用入口 + 生命周期
│       ├── config.py           # 配置管理
│       ├── database.py         # 数据库连接
│       ├── models/
│       │   └── __init__.py     # SQLAlchemy 模型
│       ├── schemas/
│       │   └── __init__.py     # Pydantic Schema
│       ├── routers/
│       │   ├── webhooks.py     # Webhook 接收
│       │   ├── incidents.py    # Incident API
│       │   ├── runbooks.py     # Runbook API
│       │   ├── assets.py       # 资产 API
│       │   └── discovery.py    # 目标发现 API
│       └── services/
│           ├── netbox_sync.py      # NetBox 同步
│           ├── event_processor.py  # 事件标准化
│           ├── incident_engine.py  # Incident 聚合
│           └── runbook_engine.py   # Runbook 执行
├── configs/
│   ├── prometheus/
│   │   ├── prometheus.yml
│   │   ├── rules/host_alerts.yml
│   │   └── file_sd/netbox_targets.json
│   ├── alertmanager/
│   │   └── alertmanager.yml
│   ├── grafana/
│   │   ├── provisioning/
│   │   │   ├── datasources/datasources.yml
│   │   │   └── dashboards/dashboards.yml
│   │   └── dashboards/
│   │       ├── host-overview.json
│   │       ├── log-overview.json
│   │       └── alerts-incidents.json
│   ├── loki/
│   │   └── loki-config.yml
│   └── alloy/
│       └── alloy-config.river
└── runbooks/
    ├── restart_service.sh
    ├── collect_diagnostics.sh
    └── cleanup_logs.sh
```

## 验收标准

- [x] NetBox 新建设备后 Prometheus 自动发现新目标
- [x] Grafana 同时查询 Prometheus 与 Loki 数据,3 个基础看板
- [x] Alertmanager 对次生告警实现抑制 (InstanceDown → resource)
- [x] FastAPI 接收 Alertmanager Webhook,生成 normalized_event + Incident
- [x] 3 个 Runbook 完成执行与记录
- [x] 关键处置结果写入数据库

## 开发注意事项

1. **安全**: Webhook 接口使用共享密钥校验
2. **标签**: 指标与日志统一低基数标签，避免 Loki 索引膨胀
3. **职责分离**: NetBox 是资产权威源，FastAPI 仅做缓存
4. **Runbook 安全**: 仅覆盖低风险场景，支持审批/冷却/超时/重试
5. **渐进式**: 先跑通 file_sd → 再增强关联 → 最后扩展自动化
