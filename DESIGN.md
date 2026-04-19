# 统一监控与告警治理平台 — 系统设计与实现文档

> **版本**: V1.0  
> **日期**: 2026-04-19  
> **技术方案**: NetBox + Prometheus + Alertmanager + Grafana + Alloy + Loki + FastAPI  
> **适用阶段**: 概要设计复盘、详细设计、编码实现、论文撰写

---

## 目录

- [1. 项目概述](#1-项目概述)
- [2. 系统架构设计](#2-系统架构设计)
- [3. 模块详细设计](#3-模块详细设计)
- [4. 数据库详细设计](#4-数据库详细设计)
- [5. 接口详细设计](#5-接口详细设计)
- [6. 数据流详细设计](#6-数据流详细设计)
- [7. 关键算法设计](#7-关键算法设计)
- [8. 配置与标签体系设计](#8-配置与标签体系设计)
- [9. 部署架构实现](#9-部署架构实现)
- [10. 测试与验证](#10-测试与验证)

---

## 1. 项目概述

### 1.1 项目背景

传统机房运维依赖人工巡检与碎片化工具链，存在资产视图不统一、告警噪声高、根因定位难、处置留痕不足等痛点。本项目以"最小可用闭环"为目标，建设覆盖"资产建模 → 监控采集 → 告警治理 → 事件归一化 → 自动化处置"全链路的统一监控与告警治理平台。

### 1.2 技术选型理由

| 组件 | 选型 | 选型理由 |
|------|------|----------|
| 资产管理 | NetBox v4.1 | 开源网络权威源，REST API 完善，自定义字段扩展性强，支持 Journal 回写 |
| 指标采集 | Prometheus v2.51.0 | 云原生事实标准，file_sd 机制适配动态发现，Recording/Alerting Rules 成熟 |
| 告警治理 | Alertmanager v0.27.0 | 原生分组/抑制/静默/路由，与 Prometheus 无缝集成 |
| 可视化 | Grafana v10.4.1 | 多数据源统一查询，告警运营能力，看板配置可导出/导入 |
| 日志采集 | Alloy v1.0.0 | Promtail 替代方案，Grafana 官方维护，支持多来源采集 |
| 日志存储 | Loki v3.0.0 | 标签化索引，低基数友好，资源开销远低于 ES |
| 业务层 | FastAPI (Python 3.11) | 异步高性能，类型安全，自动 OpenAPI 文档，生态丰富 |

### 1.3 设计约束

- **权威源单一**: NetBox 是资产事实的唯一来源，FastAPI 仅做缓存不双写
- **职责清晰**: Prometheus 负责规则，Alertmanager 负责治理，FastAPI 负责业务建模
- **先跑通再增强**: 第一期 file_sd + 基础规则 + 3 个 Runbook，后续演进至 http_sd
- **标签低基数**: 指标与日志统一使用 site/rack/device/service/env/owner/criticality
- **Runbook 低风险**: 仅覆盖服务重启、诊断采集、日志清理等低风险场景

---

## 2. 系统架构设计

### 2.1 总体架构

系统按五层架构组织，每层职责明确，层间通过标准化接口交互：

```
┌─────────────────────────────────────────────────────────────────────┐
│                        业务展示层 (Presentation)                      │
│   ┌─────────────┐  ┌──────────────┐  ┌──────────────┐              │
│   │   Grafana   │  │  FastAPI Docs│  │  NetBox WebUI │              │
│   │  统一看板    │  │  Swagger UI  │  │  资产管理     │              │
│   └──────┬──────┘  └──────┬───────┘  └──────┬───────┘              │
├──────────┼────────────────┼─────────────────┼───────────────────────┤
│          │        业务事件层 (Business Event)  │                       │
│          │    ┌───────────┴────────────┐     │                       │
│          │    │       FastAPI          │     │                       │
│          │    │  ┌─────┐ ┌──────────┐  │     │                       │
│          │    │  │事件  │ │ Incident │  │     │                       │
│          │    │  │标准化│ │  引擎    │  │     │                       │
│          │    │  └─────┘ └────┬─────┘  │     │                       │
│          │    │  ┌───────────┴──────┐  │     │                       │
│          │    │  │   Runbook 引擎   │  │     │                       │
│          │    │  └──────────────────┘  │     │                       │
│          │    └───────────┬────────────┘     │                       │
├──────────┼────────────────┼─────────────────┼───────────────────────┤
│          │      治理与展示层 (Governance)      │                       │
│   ┌──────┴──────┐  ┌─────┴──────┐           │                       │
│   │Alertmanager │  │  Grafana   │           │                       │
│   │ 分组/抑制/   │  │ 查询/告警  │           │                       │
│   │ 静默/路由    │  │ 运营      │           │                       │
│   └──────┬──────┘  └────────────┘           │                       │
├──────────┼──────────────────────────────────┼───────────────────────┤
│          │     采集与规则层 (Collection)       │                       │
│   ┌──────┴──────┐  ┌────────────┐  ┌───────┴───────┐              │
│   │ Prometheus  │  │   Loki     │  │    Alloy      │              │
│   │ 指标采集+    │  │ 日志存储+  │  │  日志采集     │              │
│   │ 规则评估     │  │ 日志规则   │  │  Agent       │              │
│   └──────┬──────┘  └────────────┘  └───────────────┘              │
├──────────┼─────────────────────────────────────────────────────────┤
│          │      资产与上下文层 (Asset Context)                       │
│   ┌──────┴──────────────────────────────────────┐                  │
│   │  NetBox (权威源)                              │                  │
│   │  Site / Rack / Device / Interface / IP       │                  │
│   │  Custom Fields: monitoring_enabled,          │                  │
│   │  criticality, owner_team, service_name, env  │                  │
│   └─────────────────────────────────────────────┘                  │
└─────────────────────────────────────────────────────────────────────┘
```

### 2.2 组件交互视图

```
                     ┌───────────────┐
                     │   运维工程师    │
                     └───┬───────┬───┘
                         │       │
                    浏览器 │       │ API调用
                         │       │
              ┌──────────▼─┐   ┌─▼──────────┐
              │  Grafana   │   │   FastAPI   │
              │  :3000     │   │   :8080     │
              └──┬─────┬───┘   └─┬──┬──┬──┬──┘
                 │     │         │  │  │  │
          PromQL │     │ LogQL   │  │  │  │ Webhook
                 │     │         │  │  │  │
         ┌───────▼──┐ ┌▼──────┐  │  │  │  │
         │Prometheus│ │ Loki  │  │  │  │  │
         │ :9090    │ │ :3100 │  │  │  │  │
         └────┬─────┘ └───┬───┘  │  │  │  │
              │           │      │  │  │  │
         rules│           │      │  │  │  │
              │           │      │  │  │  │
         ┌────▼───────────▼──────┘  │  │  │
         │                         │  │  │
         │    ┌────────────┐       │  │  │
         │    │ Alertmanager│──────┘  │  │
         │    │  :9093      │         │  │
         │    └─────────────┘         │  │
         │                            │  │
         │    ┌────────────┐          │  │
         │    │   NetBox   │─────────┘  │
         │    │  :8000     │            │
         │    └────────────┘            │
         │                              │
         │    ┌────────────┐            │
         │    │ PostgreSQL │───────────┘
         │    │  :5432     │
         │    └────────────┘
         │
    scrape│
         │
    ┌────▼────────┐
    │node_exporter│
    │  :9100      │
    └─────────────┘
```

### 2.3 网络与端口规划

| 服务 | 容器端口 | 宿主机端口 | 协议 | 访问范围 |
|------|----------|------------|------|----------|
| FastAPI | 8080 | 8080 | HTTP | 对外 |
| NetBox | 8080 | 8000 | HTTP | 对外 |
| Prometheus | 9090 | 9090 | HTTP | 建议内网 |
| Alertmanager | 9093 | 9093 | HTTP | 建议内网 |
| Grafana | 3000 | 3000 | HTTP | 对外 |
| Loki | 3100 | 3100 | HTTP | 内部 |
| Alloy | 12345 | 12345 | HTTP | 内部 |
| PostgreSQL | 5432 | — | TCP | 内部 |
| Redis | 6379 | — | TCP | 内部 |
| node-exporter | 9100 | 9100 | HTTP | 内部 |

### 2.4 服务发现机制

采用两阶段服务发现策略：

**第一期 — file_sd (已实现)**:

```
NetBox → FastAPI (定时同步) → 生成 JSON 文件 → Prometheus 读取
```

- FastAPI 每 300 秒从 NetBox 拉取 `monitoring_enabled=true` 的设备
- 将设备 IP + 标签写入 `configs/prometheus/file_sd/netbox_targets.json`
- Prometheus 每 30 秒自动加载文件变更
- 优点：简单、稳定、无需额外端口暴露

**第二期 — http_sd (预留)**:

```
Prometheus → HTTP GET → FastAPI /discovery/prometheus/targets → JSON 响应
```

- 已预留 `/discovery/prometheus/targets` 接口
- 优点：实时性更强，无需共享文件系统

---

## 3. 模块详细设计

### 3.1 模块分解总览

| 编号 | 模块 | 实现文件 | 核心职责 |
|------|------|----------|----------|
| M1 | 资产同步模块 | `services/netbox_sync.py` | 从 NetBox REST API 拉取设备数据，更新本地缓存 |
| M2 | 目标发现模块 | `services/netbox_sync.py` | 根据资产缓存生成 Prometheus file_sd JSON |
| M3 | 告警治理模块 | `configs/alertmanager/` | Alertmanager 分组、抑制、静默、路由配置 |
| M4 | 事件接入模块 | `routers/webhooks.py` | 接收 Alertmanager / NetBox Webhook |
| M5 | 事件标准化模块 | `services/event_processor.py` | 原始告警 → normalized_event |
| M6 | Incident 引擎 | `services/incident_engine.py` | 事件聚合为 Incident，生命周期管理 |
| M7 | Runbook 引擎 | `services/runbook_engine.py` | 脚本执行、审批、冷却、超时、重试控制 |
| M8 | 反馈回写模块 | (内嵌于 Runbook 引擎) | 执行结果写入数据库，预留 NetBox Journal 回写 |

### 3.2 M1 — 资产同步模块

#### 3.2.1 功能描述

定时调用 NetBox REST API `/api/dcim/devices/`，获取全部设备信息（含自定义字段），与本地 `asset_cache` 表进行增量同步。

#### 3.2.2 核心流程

```
                    ┌──────────────────┐
                    │  定时触发器       │
                    │  (每 300 秒)      │
                    └────────┬─────────┘
                             │
                    ┌────────▼─────────┐
                    │  调用 NetBox API  │
                    │  GET /api/dcim/  │
                    │  devices/?limit  │
                    │  =200            │
                    └────────┬─────────┘
                             │
                    ┌────────▼─────────┐
                    │  处理分页         │
                    │  while next:     │
                    │    get next URL  │
                    └────────┬─────────┘
                             │
                    ┌────────▼─────────┐
                    │  遍历每台设备      │
                    └────────┬─────────┘
                             │
                    ┌────────▼─────────┐     ┌──────────────┐
                    │  按 netbox_id     │────▶│ 不存在：INSERT │
                    │  查询本地缓存     │     │ 存在：UPDATE   │
                    └────────┬─────────┘     └──────────────┘
                             │
                    ┌────────▼─────────┐
                    │  提交事务         │
                    │  返回同步摘要     │
                    └──────────────────┘
```

#### 3.2.3 数据映射规则

| NetBox 字段 | asset_cache 字段 | 提取方式 |
|-------------|------------------|----------|
| `id` | `netbox_id` | 直接映射 |
| `name` | `device_name` | 直接映射 |
| `device_role.name` | `device_role` | 嵌套对象取 name |
| `device_type.model` | `device_type` | 嵌套对象取 model |
| `site.name` | `site` | 嵌套对象取 name |
| `rack.name` | `rack` | 嵌套对象取 name |
| `position` | `position` | 直接映射 |
| `primary_ip.address` | `primary_ip` | 取地址部分，去掉 CIDR |
| `status.value` | `status` | 嵌套对象取 value |
| `custom_fields.monitoring_enabled` | `monitoring_enabled` | 布尔值，默认 true |
| `custom_fields.criticality` | `criticality` | 枚举值，默认 P3 |
| `custom_fields.owner_team` | `owner_team` | 字符串 |
| `custom_fields.service_name` | `service_name` | 字符串 |
| `custom_fields.env` | `env` | 枚举值，默认 lab |
| `custom_fields.runbook_id` | `runbook_id` | 字符串 |

#### 3.2.4 异常处理

| 异常场景 | 处理策略 |
|----------|----------|
| NetBox 不可达 | 记录错误日志，返回空摘要，下次重试 |
| API 返回非 200 | 记录状态码和响应前 200 字符，跳过本次同步 |
| 单设备同步失败 | 记录异常，继续处理其余设备 |
| 分页 URL 异常 | 替换 localhost 为配置的 NetBox 地址 |

### 3.3 M2 — 目标发现模块

#### 3.3.1 功能描述

从 `asset_cache` 表查询 `monitoring_enabled=true AND primary_ip IS NOT NULL` 的设备，生成 Prometheus file_sd JSON 文件。

#### 3.3.2 输出格式

```json
[
  {
    "targets": ["192.168.1.10:9100"],
    "labels": {
      "device": "web-server-01",
      "site": "lab",
      "rack": "rack-01",
      "service": "web-api",
      "env": "lab",
      "owner": "platform-team",
      "criticality": "P1"
    }
  }
]
```

- `targets`: 设备 IP + node_exporter 端口
- `labels`: 7 个低基数标签，用于后续告警路由和看板过滤

#### 3.3.3 触发时机

| 触发方式 | 时机 | 说明 |
|----------|------|------|
| 定时触发 | 资产同步完成后自动调用 | 确保最新资产反映到监控目标 |
| 手动触发 | `POST /assets/generate-file-sd` | 运维人员手动刷新 |
| API 触发 | `POST /assets/sync` 后自动调用 | 同步 + 刷新一体化 |

### 3.4 M4 — 事件接入模块

#### 3.4.1 功能描述

提供 HTTP Webhook 端点，接收来自 Alertmanager 和 NetBox 的事件通知。

#### 3.4.2 Webhook 安全机制

采用 Bearer Token 共享密钥校验：

```python
# 请求头
Authorization: Bearer <ALERTMANAGER_WEBHOOK_SECRET>

# 校验逻辑
if authorization != f"Bearer {settings.ALERTMANAGER_WEBHOOK_SECRET}":
    if authorization != settings.ALERTMANAGER_WEBHOOK_SECRET:
        raise HTTPException(401)
```

支持两种格式：`Bearer <token>` 和纯 `<token>`，兼容不同 Alertmanager 版本。

#### 3.4.3 Alertmanager Payload 处理

接收标准 Alertmanager webhook 格式（v4）：

```json
{
  "version": "4",
  "groupKey": "{}:{alertname=\"HighCpu\"}",
  "status": "firing",
  "receiver": "fastapi-webhook",
  "alerts": [
    {
      "status": "firing",
      "labels": { "alertname": "HighCpuUsage", "device": "web-01", ... },
      "annotations": { "summary": "CPU > 85%" },
      "startsAt": "2026-04-19T06:00:00Z",
      "fingerprint": "abc123def456"
    }
  ]
}
```

### 3.5 M5 — 事件标准化模块

#### 3.5.1 功能描述

将异构告警（Alertmanager、日志侧）统一转换为 `normalized_event` 记录。

#### 3.5.2 标准化流程

```
  Alertmanager Alert
        │
        ▼
  ┌─────────────┐
  │ 写入 raw_alert │  (保留原始载荷)
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │ 生成指纹     │  SHA256(alertname|instance|device)[:16]
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐     ┌─────────────────────┐
  │ 查询已有事件  │────▶│ 存在：更新 last_seen │
  │ by fingerprint│    │ + status + annotations│
  └──────┬──────┘     └─────────────────────┘
         │ 不存在
         ▼
  ┌─────────────┐
  │ 创建新事件   │
  │ normalized_  │
  │ event        │
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │ 送入 Incident│
  │ 引擎         │
  └─────────────┘
```

#### 3.5.3 字段映射

| Alertmanager 字段 | normalized_event 字段 | 说明 |
|-------------------|----------------------|------|
| `labels.alertname` | `event_name` | 告警名称 |
| `labels.alert_class` | `alert_class` | resource/availability/service |
| `labels.severity` | `severity` | critical/warning/info |
| `labels.device` 或 `instance` | `device` | 优先 device，fallback 取 instance 的 host 部分 |
| `labels.service` | `service` | 服务名 |
| `labels.site` | `site` | 站点 |
| `labels.rack` | `rack` | 机柜 |
| `fingerprint` (SHA256) | `fingerprint` | 去重键 |
| `status` | `status` | firing/resolved |
| `startsAt` | `first_seen` | ISO 时间解析 |
| — | `raw_ref` | 关联 raw_alert.id |

#### 3.5.4 指纹生成算法

```python
def _make_fingerprint(alert: dict) -> str:
    labels = alert.get("labels", {})
    parts = [
        labels.get("alertname", ""),
        labels.get("instance", ""),
        labels.get("device", ""),
    ]
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]
```

- 输入：`alertname|instance|device`
- 输出：16 位十六进制字符串
- 特点：相同告警产生相同指纹，实现幂等去重

### 3.6 M6 — Incident 引擎

#### 3.6.1 功能描述

将 normalized_event 按轻量可解释规则聚合为 Incident，管理 Incident 生命周期（open → ack → resolved）。

#### 3.6.2 四条聚合规则

**规则 1：同设备同告警类型合并**

```
IF event.device == existing_incident.root_ci
   AND event.status == "firing"
   AND existing_incident.status == "open"
   AND existing_incident.last_seen >= now() - 5min
THEN merge event into existing incident
```

- 目的：同一设备的同类告警在短时间内合并，避免创建大量重复 Incident
- 窗口：5 分钟

**规则 2：InstanceDown 抑制资源告警**

```
IF event.alert_class == "resource"
   AND exists active_incident:
       incident.root_ci == event.device
       AND incident contains event_name == "InstanceDown"
       AND incident.status == "open"
THEN suppress event (don't create incident)
```

- 目的：节点宕机时，不再为该节点的 CPU/内存/磁盘告警创建 Incident
- 原理：根因告警已覆盖症状告警

**规则 3：同机柜 critical 聚合**

```
IF event.severity == "critical"
   AND event.rack is not null
   AND exists active_incident:
       incident.rack == event.rack
       AND incident.severity == "critical"
       AND incident.status == "open"
       AND incident.last_seen >= now() - 5min
THEN merge event into rack incident
```

- 目的：同机柜多个 critical 事件（如断电）聚合为一个机柜级 Incident
- 场景：机柜电源故障导致多台设备同时告警

**规则 4：资产变更关联标记**

```
IF exists recent_asset_change:
    asset_cache.device_name == event.device
    AND asset_cache.last_synced >= now() - 10min
THEN set incident.change_related = true
```

- 目的：标记可能与近期资产变更相关的 Incident
- 用途：辅助根因分析，判断告警是否由变更引起

#### 3.6.3 状态机

```
          ┌───────────────────────────┐
          │                           │
    ┌─────▼─────┐   ack    ┌─────────┴──┐  resolve  ┌──────────┐
    │           │─────────▶│            │──────────▶│          │
    │   open    │          │    ack     │           │ resolved │
    │           │◀─────────│            │           │          │
    └───────────┘  reopen  └────────────┘           └──────────┘
```

| 状态 | 含义 | 允许操作 |
|------|------|----------|
| `open` | 新创建，待处理 | ack, resolve |
| `ack` | 已确认，处理中 | resolve |
| `resolved` | 已解决 | — (终态) |

#### 3.6.4 Severity 晋升

当合并事件时，如果新事件的 severity 高于当前 Incident 的 severity，自动晋升：

```python
def _severity_rank(severity: str) -> int:
    return {"critical": 3, "warning": 2, "info": 1}.get(severity, 0)

if _severity_rank(event.severity) > _severity_rank(existing.severity):
    existing.severity = event.severity
```

### 3.7 M7 — Runbook 引擎

#### 3.7.1 功能描述

执行预定义的自动化运维脚本，支持审批、冷却、超时、重试等安全控制。

#### 3.7.2 执行流程

```
  ┌──────────────┐
  │ 触发执行      │  (手动/自动)
  └──────┬───────┘
         │
  ┌──────▼───────┐     ┌──────────────────┐
  │ 检查 Runbook  │────▶│ 不存在/未激活     │──▶ 返回错误
  │ 是否存在      │     └──────────────────┘
  └──────┬───────┘
         │ 存在且激活
  ┌──────▼───────┐     ┌──────────────────┐
  │ 检查冷却期    │────▶│ 在冷却期内       │──▶ 返回 "cooldown"
  │ cooldown_sec  │     └──────────────────┘
  └──────┬───────┘
         │ 冷却期已过
  ┌──────▼───────┐     ┌──────────────────┐
  │ 检查审批      │────▶│ 需要审批且自动   │──▶ 返回 "pending"
  │ approval_     │     │ 触发             │     (等待人工审批)
  │ required      │     └──────────────────┘
  └──────┬───────┘
         │ 审批通过或手动触发
  ┌──────▼───────┐
  │ 创建执行记录  │
  │ result=pending│
  └──────┬───────┘
         │
  ┌──────▼───────────────────────────────┐
  │  WHILE attempts < max_retry + 1:     │
  │    ┌─────────────────────────────┐   │
  │    │ subprocess 执行脚本          │   │
  │    │ async + timeout 控制         │   │
  │    └──────────┬──────────────────┘   │
  │               │                      │
  │    ┌──────────▼──────────────────┐   │
  │    │ exit_code == 0?             │   │
  │    │ YES → result=success, break │   │
  │    │ NO  → result=failure, retry │   │
  │    └─────────────────────────────┘   │
  │                                      │
  │    ┌─────────────────────────────┐   │
  │    │ Timeout?                    │   │
  │    │ YES → kill, result=timeout  │   │
  │    └─────────────────────────────┘   │
  └──────────────────┬───────────────────┘
                     │
  ┌──────────────────▼───────────────────┐
  │  更新执行记录                          │
  │  result, exit_code, stdout, stderr,  │
  │  duration_sec, ended_at              │
  └──────────────────────────────────────┘
```

#### 3.7.3 安全控制参数

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `auto_enabled` | bool | false | 是否自动触发 |
| `approval_required` | bool | true | 自动触发时是否需要人工审批 |
| `cooldown_sec` | int | 300 | 两次执行之间的最小间隔 |
| `max_retry` | int | 1 | 失败后最大重试次数 |
| `timeout_sec` | int | 120 | 单次执行超时时间 |

#### 3.7.4 预置 Runbook

| 名称 | 脚本 | trigger_class | 自动 | 需审批 | 冷却 |
|------|------|---------------|------|--------|------|
| Service Restart | `restart_service.sh` | service | ❌ | ✅ | 300s |
| Diagnostic Collection | `collect_diagnostics.sh` | resource | ✅ | ❌ | 600s |
| Log Cleanup | `cleanup_logs.sh` | resource | ❌ | ✅ | 1800s |

### 3.8 M8 — 反馈回写模块

#### 3.8.1 功能描述

将 Runbook 执行结果和 Incident 处置结论写入平台数据库，并预留 NetBox Journal 回写接口。

#### 3.8.2 已实现的回写

| 回写目标 | 数据 | 触发时机 |
|----------|------|----------|
| `runbook_execution` 表 | stdout, stderr, exit_code, duration | Runbook 执行完成后 |
| `incident` 表 | status, notes, resolved_at, ack_at | Incident 操作时 |

#### 3.8.3 预留的 NetBox Journal 回写

```python
# 伪代码 — 预留接口
async def write_to_netbox_journal(device_name: str, action: str, notes: str):
    """将处置结果写入 NetBox 设备的 Journal 记录"""
    device_id = await get_netbox_device_id(device_name)
    await client.post(
        f"{NETBOX_URL}/api/dcim/devices/{device_id}/journal-entries/",
        json={"kind": "info", "comments": f"[{action}] {notes}"},
        headers={"Authorization": f"Token {NETBOX_TOKEN}"}
    )
```

---

## 4. 数据库详细设计

### 4.1 ER 关系图

```
┌──────────────────┐       ┌──────────────────┐
│   asset_cache    │       │  topology_edge   │
├──────────────────┤       ├──────────────────┤
│ id (PK, UUID)    │◄──┐   │ id (PK, UUID)    │
│ netbox_id (UNQ)  │   │   │ src_ci (FK) ─────┼──▶ asset_cache.device_name
│ device_name      │   └───┤ dst_ci           │
│ site             │       │ edge_type        │
│ rack             │       │ properties (JSON)│
│ primary_ip       │       │ created_at       │
│ monitoring_enabled│      └──────────────────┘
│ criticality      │
│ service_name     │       ┌──────────────────┐
│ env              │       │    raw_alert     │
│ ...              │       ├──────────────────┤
└──────────────────┘       │ id (PK, UUID)    │◄───┐
                           │ source           │    │
                           │ source_event_id  │    │
                           │ payload_json     │    │
                           │ received_at      │    │
                           └──────────────────┘    │
                                                   │
┌──────────────────┐       ┌──────────────────┐    │
│normalized_event  │       │ incident         │    │
├──────────────────┤       ├──────────────────┤    │
│ id (PK, UUID)    │       │ id (PK, UUID)    │    │
│ event_name       │       │ incident_no (UNQ)│    │
│ alert_class      │       │ title            │    │
│ severity         │       │ root_ci          │    │
│ fingerprint (UNQ)│       │ site             │    │
│ device           │       │ rack             │    │
│ service          │       │ status           │    │
│ status           │       │ severity         │    │
│ raw_ref (FK) ────┼──────▶│ change_related   │    │
│ labels (JSON)    │       │ first_seen       │    │
│ annotations (JSON│       │ notes            │    │
│ ...              │       └────────┬─────────┘    │
└────────┬─────────┘                │              │
         │                          │              │
         │         ┌────────────────▼──────────┐   │
         │         │   incident_event_map      │   │
         │         ├───────────────────────────┤   │
         └────────▶│ event_id (FK)             │   │
                   │ incident_id (FK) ─────────┼───┘
                   │ relation_type             │
                   └───────────────────────────┘

┌──────────────────┐       ┌──────────────────┐
│    runbook       │       │runbook_execution │
├──────────────────┤       ├──────────────────┤
│ id (PK, UUID)    │◄──┐   │ id (PK, UUID)    │
│ name (UNQ)       │   │   │ runbook_id (FK) ─┼───┘
│ trigger_class    │   └───┤ incident_id (FK) │──▶ incident.id
│ script_path      │       │ triggered_by     │
│ auto_enabled     │       │ result           │
│ approval_required│       │ exit_code        │
│ cooldown_sec     │       │ stdout           │
│ max_retry        │       │ stderr           │
│ timeout_sec      │       │ duration_sec     │
│ is_active        │       │ started_at       │
└──────────────────┘       └──────────────────┘
```

### 4.2 表结构定义

#### 4.2.1 asset_cache — 资产缓存表

```sql
CREATE TABLE asset_cache (
    id                  UUID PRIMARY KEY,
    netbox_id           INTEGER NOT NULL UNIQUE,          -- NetBox 设备 ID
    device_name         VARCHAR(255) NOT NULL,             -- 设备名称
    device_role         VARCHAR(100) DEFAULT '',           -- 设备角色
    device_type         VARCHAR(100) DEFAULT '',           -- 设备型号
    site                VARCHAR(100) DEFAULT '',           -- 站点
    rack                VARCHAR(100) DEFAULT '',           -- 机柜
    position            INTEGER,                           -- 机柜位置
    primary_ip          VARCHAR(64),                       -- 主 IP
    status              VARCHAR(50) DEFAULT 'active',      -- 状态
    monitoring_enabled  BOOLEAN DEFAULT TRUE,              -- 是否纳入监控
    criticality         VARCHAR(10) DEFAULT 'P3',          -- 优先级
    owner_team          VARCHAR(100) DEFAULT '',           -- 负责团队
    service_name        VARCHAR(100) DEFAULT '',           -- 服务名
    env                 VARCHAR(50) DEFAULT 'lab',         -- 环境
    runbook_id          VARCHAR(255),                      -- 关联 Runbook
    last_synced         TIMESTAMP DEFAULT NOW(),           -- 最后同步时间
    raw_json            JSON                               -- 原始 NetBox 数据
);

CREATE INDEX ix_asset_cache_device_name ON asset_cache (device_name);
CREATE INDEX ix_asset_cache_site ON asset_cache (site);
CREATE INDEX ix_asset_cache_rack ON asset_cache (rack);
CREATE INDEX ix_asset_cache_monitoring_enabled ON asset_cache (monitoring_enabled);
CREATE INDEX ix_asset_cache_criticality ON asset_cache (criticality);
CREATE INDEX ix_asset_cache_service_name ON asset_cache (service_name);
CREATE INDEX ix_asset_cache_env ON asset_cache (env);
```

**索引策略**:
- `device_name`: 查询/关联频率最高
- `site`, `rack`: 按维度过滤
- `monitoring_enabled`: file_sd 生成的核心过滤条件
- `criticality`, `service_name`, `env`: 业务维度过滤

#### 4.2.2 normalized_event — 标准化事件表

```sql
CREATE TABLE normalized_event (
    id          UUID PRIMARY KEY,
    source      VARCHAR(50) NOT NULL,           -- 来源 (alertmanager/loki/manual)
    event_name  VARCHAR(255) NOT NULL,           -- 事件名称
    alert_class VARCHAR(50) NOT NULL,            -- 分类 (resource/availability/service)
    severity    VARCHAR(20) NOT NULL,            -- 级别 (critical/warning/info)
    fingerprint VARCHAR(255) NOT NULL UNIQUE,    -- 去重指纹
    device      VARCHAR(255),                    -- 设备名
    service     VARCHAR(100),                    -- 服务名
    site        VARCHAR(100),                    -- 站点
    rack        VARCHAR(100),                    -- 机柜
    status      VARCHAR(20) DEFAULT 'firing',    -- firing/resolved
    first_seen  TIMESTAMP DEFAULT NOW(),         -- 首次出现
    last_seen   TIMESTAMP DEFAULT NOW(),         -- 最后出现
    raw_ref     UUID REFERENCES raw_alert(id),   -- 原始告警引用
    labels      JSON,                            -- 原始标签
    annotations JSON                             -- 原始注释
);

CREATE UNIQUE INDEX ix_normalized_event_fingerprint ON normalized_event (fingerprint);
CREATE INDEX ix_normalized_event_device ON normalized_event (device);
CREATE INDEX ix_normalized_event_status ON normalized_event (status);
CREATE INDEX ix_normalized_event_severity ON normalized_event (severity);
CREATE INDEX ix_normalized_event_event_name ON normalized_event (event_name);
CREATE INDEX ix_normalized_event_alert_class ON normalized_event (alert_class);
CREATE INDEX idx_normalized_event_device_status ON normalized_event (device, status);
```

**fingerprint 唯一约束**: 保证同一告警不会重复写入，实现幂等性。

#### 4.2.3 incident — 故障实体表

```sql
CREATE TABLE incident (
    id               UUID PRIMARY KEY,
    incident_no      INTEGER NOT NULL UNIQUE,          -- 递增编号
    title            VARCHAR(500) NOT NULL,             -- 标题
    root_ci          VARCHAR(255),                      -- 根因设备
    site             VARCHAR(100),                      -- 站点
    rack             VARCHAR(100),                      -- 机柜
    status           VARCHAR(20) DEFAULT 'open',        -- open/ack/resolved
    severity         VARCHAR(20) DEFAULT 'warning',     -- critical/warning/info
    change_related   BOOLEAN DEFAULT FALSE,             -- 是否与变更相关
    first_seen       TIMESTAMP DEFAULT NOW(),           -- 首次出现
    last_seen        TIMESTAMP DEFAULT NOW(),           -- 最后更新
    resolved_at      TIMESTAMP,                         -- 解决时间
    acknowledged_at  TIMESTAMP,                         -- 确认时间
    notes            TEXT DEFAULT ''                     -- 备注
);

CREATE INDEX ix_incident_status ON incident (status);
CREATE INDEX ix_incident_severity ON incident (severity);
CREATE INDEX ix_incident_root_ci ON incident (root_ci);
CREATE INDEX idx_incident_status_severity ON incident (status, severity);
```

**incident_no 生成策略**: 查询 `MAX(incident_no) + 1` 手动生成，兼容 SQLite 和 PostgreSQL。

#### 4.2.4 runbook / runbook_execution — Runbook 表

```sql
CREATE TABLE runbook (
    id                UUID PRIMARY KEY,
    name              VARCHAR(255) NOT NULL UNIQUE,
    description       TEXT DEFAULT '',
    trigger_class     VARCHAR(50) NOT NULL,             -- resource/availability/service
    script_path       VARCHAR(500) NOT NULL,
    auto_enabled      BOOLEAN DEFAULT FALSE,
    approval_required BOOLEAN DEFAULT TRUE,
    cooldown_sec      INTEGER DEFAULT 300,
    max_retry         INTEGER DEFAULT 1,
    timeout_sec       INTEGER DEFAULT 120,
    is_active         BOOLEAN DEFAULT TRUE,
    created_at        TIMESTAMP DEFAULT NOW(),
    updated_at        TIMESTAMP DEFAULT NOW()
);

CREATE TABLE runbook_execution (
    id            UUID PRIMARY KEY,
    runbook_id    UUID NOT NULL REFERENCES runbook(id),
    incident_id   UUID REFERENCES incident(id),
    triggered_by  VARCHAR(50) DEFAULT 'auto',           -- auto/manual
    result        VARCHAR(20) DEFAULT 'pending',        -- pending/success/failure/timeout
    exit_code     INTEGER,
    stdout        TEXT DEFAULT '',
    stderr        TEXT DEFAULT '',
    started_at    TIMESTAMP DEFAULT NOW(),
    ended_at      TIMESTAMP,
    duration_sec  FLOAT,
    error_message TEXT DEFAULT ''
);

CREATE INDEX ix_runbook_trigger_class ON runbook (trigger_class);
CREATE INDEX ix_runbook_execution_runbook_id ON runbook_execution (runbook_id);
CREATE INDEX ix_runbook_execution_result ON runbook_execution (result);
```

### 4.3 索引设计总结

| 表 | 索引数 | 设计原则 |
|----|--------|----------|
| asset_cache | 7 | 高频过滤字段建单列索引 |
| normalized_event | 7 | fingerprint 唯一索引 + device/status 复合索引 |
| incident | 4 | status + severity 复合索引用于列表查询 |
| raw_alert | 3 | source + received_at 复合索引用于审计查询 |
| runbook | 1 | trigger_class 用于按类别匹配 |
| runbook_execution | 3 | runbook_id + result 用于历史查询 |

---

## 5. 接口详细设计

### 5.1 接口总览

系统提供 16 个 RESTful API 端点，按资源分组：

| 分组 | 端点数 | 核心用途 |
|------|--------|----------|
| Root | 2 | 服务信息、健康检查 |
| Webhook | 2 | 接收外部事件 |
| Incident | 4 | 故障生命周期管理 |
| Runbook | 5 | 自动化脚本管理与执行 |
| Asset | 3 | 资产查询与同步 |
| Discovery | 1 | 目标发现 (Phase 2 预留) |

### 5.2 Webhook 接口

#### POST /hooks/alertmanager

**请求头**:
```
Content-Type: application/json
Authorization: Bearer <webhook-secret>
```

**请求体**: 标准 Alertmanager Webhook v4 格式

**处理逻辑**:
1. 校验 Authorization 头
2. 遍历 `alerts` 数组
3. 每个 alert → 写入 `raw_alert` → 标准化为 `normalized_event` → 送入 Incident 引擎
4. 返回处理结果

**响应**:
```json
{
  "status": "ok",
  "processed": 2,
  "results": [
    {
      "fingerprint": "92572845a26686e3",
      "event_name": "HighCpuUsage",
      "severity": "warning",
      "status": "firing",
      "device": "web-01"
    }
  ]
}
```

**错误码**:
- `401`: Webhook 密钥无效
- `500`: 处理异常

### 5.3 Incident 接口

#### GET /incidents

**查询参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| status | string | — | open/ack/resolved |
| severity | string | — | critical/warning/info |
| device | string | — | 设备名精确匹配 |
| site | string | — | 站点精确匹配 |
| page | int | 1 | 页码 |
| page_size | int | 20 | 每页数量 (max 100) |

**响应**:
```json
{
  "total": 42,
  "items": [
    {
      "id": "uuid",
      "incident_no": 7,
      "title": "HighCpuUsage on web-01",
      "root_ci": "web-01",
      "site": "lab",
      "rack": "rack-01",
      "status": "open",
      "severity": "warning",
      "change_related": false,
      "first_seen": "2026-04-19T06:00:00",
      "last_seen": "2026-04-19T06:05:00",
      "events": []
    }
  ],
  "page": 1,
  "page_size": 20
}
```

#### GET /incidents/{id}

返回 Incident 详情及关联的全部 normalized_event 列表。

#### POST /incidents/{id}/ack

**请求体**:
```json
{"notes": "已确认，正在排查"}
```

**处理**: 将 status 从 `open` 改为 `ack`，记录 `acknowledged_at`。

#### POST /incidents/{id}/resolve

**请求体**:
```json
{"notes": "已修复，根因为内存泄漏"}
```

**处理**: 将 status 改为 `resolved`，记录 `resolved_at`。

### 5.4 Runbook 接口

#### POST /runbooks

**请求体**:
```json
{
  "name": "Service Restart",
  "description": "Restart a systemd service",
  "trigger_class": "service",
  "script_path": "restart_service.sh",
  "auto_enabled": false,
  "approval_required": true,
  "cooldown_sec": 300,
  "max_retry": 1,
  "timeout_sec": 60
}
```

**校验**: name 唯一约束，冲突返回 `409`。

#### POST /runbooks/{id}/execute

**查询参数**: `incident_id` (可选) — 关联的 Incident

**处理**:
1. 校验 Runbook 存在且激活
2. 检查冷却期
3. 检查审批需求
4. 执行脚本，记录 stdout/stderr/exit_code/duration
5. 返回执行结果

**响应**:
```json
{
  "id": "uuid",
  "runbook_id": "uuid",
  "incident_id": "uuid",
  "triggered_by": "manual",
  "result": "success",
  "exit_code": 0,
  "stdout": "=== Diagnostic Collection Runbook ===\n...",
  "stderr": "",
  "started_at": "2026-04-19T06:11:45",
  "ended_at": "2026-04-19T06:11:45",
  "duration_sec": 0.264,
  "error_message": ""
}
```

### 5.5 接口安全设计

| 措施 | 范围 | 实现 |
|------|------|------|
| Bearer Token 校验 | Webhook 端点 | `Authorization: Bearer <secret>` |
| CORS 中间件 | 全部端点 | FastAPI CORSMiddleware |
| 输入验证 | 全部端点 | Pydantic Schema 自动校验 |
| 分页限制 | 列表端点 | `page_size` 上限 100 |

---

## 6. 数据流详细设计

### 6.1 核心数据流

#### 流 1: 资产驱动目标发现

```
NetBox API                  FastAPI                    Prometheus
   │                           │                           │
   │  GET /api/dcim/devices    │                           │
   │◄──────────────────────────┤                           │
   │  200 OK (device list)     │                           │
   │──────────────────────────►│                           │
   │                           │  更新 asset_cache 表       │
   │                           │                           │
   │                           │  查询 monitoring_enabled   │
   │                           │  = true 的设备             │
   │                           │                           │
   │                           │  生成 netbox_targets.json  │
   │                           │──────────────────────────►│
   │                           │                           │  每30s读取文件
   │                           │                           │  加载新目标
   │                           │                           │
   │                           │                           │  scrape 目标
   │                           │                           │  (每15s)
```

**时序说明**:
1. T+0s: FastAPI 定时器触发 (每 300s)
2. T+0.1s: 调用 NetBox API 获取设备列表
3. T+0.5s: 更新 asset_cache 表
4. T+0.6s: 生成 file_sd JSON 文件
5. T+30s: Prometheus 下次 file_sd 刷新，加载新目标
6. T+45s: Prometheus 开始采集新目标指标

**最大延迟**: 约 345 秒 (300s 同步 + 30s file_sd 刷新 + 15s scrape)

#### 流 2: 告警全链路

```
node_exporter    Prometheus    Alertmanager    FastAPI       Database
     │               │              │             │             │
     │  scrape :9100 │              │             │             │
     │──────────────►│              │             │             │
     │               │  评估规则     │             │             │
     │               │  (每15s)     │             │             │
     │               │              │             │             │
     │               │  触发告警     │             │             │
     │               │─────────────►│             │             │
     │               │              │             │             │
     │               │              │ 分组/抑制    │             │
     │               │              │ 判断路由     │             │
     │               │              │             │             │
     │               │              │ POST webhook│             │
     │               │              │────────────►│             │
     │               │              │             │             │
     │               │              │             │ 写 raw_alert │
     │               │              │             │────────────►│
     │               │              │             │             │
     │               │              │             │ 标准化事件    │
     │               │              │             │ 写 normalized│
     │               │              │             │ _event      │
     │               │              │             │────────────►│
     │               │              │             │             │
     │               │              │             │ Incident    │
     │               │              │             │ 引擎处理     │
     │               │              │             │────────────►│
     │               │              │             │             │
     │  resolved     │              │             │             │
     │──────────────►│              │             │             │
     │               │─────────────►│────────────►│             │
     │               │              │             │ 更新 status  │
     │               │              │             │ = resolved  │
     │               │              │             │────────────►│
```

#### 流 3: Runbook 执行

```
Incident 引擎 / 手动 API      Runbook 引擎          OS              Database
        │                        │                   │                 │
        │  触发执行               │                   │                 │
        │───────────────────────►│                   │                 │
        │                        │                   │                 │
        │                        │ 检查冷却/审批      │                 │
        │                        │ 创建执行记录       │                 │
        │                        │──────────────────────────────────────►│
        │                        │                   │                 │
        │                        │ bash script.sh   │                 │
        │                        │──────────────────►│                 │
        │                        │                   │                 │
        │                        │   stdout/stderr   │                 │
        │                        │◄──────────────────│                 │
        │                        │                   │                 │
        │                        │ 更新执行结果       │                 │
        │                        │──────────────────────────────────────►│
        │                        │                   │                 │
        │  返回结果               │                   │                 │
        │◄───────────────────────│                   │                 │
```

### 6.2 数据流时序约束

| 流程 | 最大延迟 | 约束说明 |
|------|----------|----------|
| 资产变更 → 目标发现 | 345s | 300s 同步 + 30s file_sd + 15s scrape |
| 指标异常 → 告警触发 | 30s | 2m for + 15s scrape + 15s evaluate |
| 告警触发 → Webhook 到达 | 5s | Alertmanager group_wait (30s max) |
| Webhook → Incident 创建 | 2s | 本地处理，无外部依赖 |
| Incident → Runbook 执行 | 1s | 自动触发时立即执行 |

---

## 7. 关键算法设计

### 7.1 Incident 聚合算法

```python
async def process_event_for_incident(db, event):
    """
    输入: NormalizedEvent (firing)
    输出: Incident (合并或新建)

    规则优先级:
    1. InstanceDown 抑制资源告警 (最高优先)
    2. 同设备合并
    3. 同机柜 critical 聚合
    4. 新建 Incident
    """

    # Step 1: 检查抑制
    if event.alert_class == "resource":
        if await _check_instance_down_suppression(db, event):
            return None  # 被抑制，不创建 Incident

    # Step 2: 查找可合并的 Incident
    existing = await _find_mergeable_incident(db, event)
    if existing:
        # 合并事件到已有 Incident
        map_event_to_incident(existing, event)
        # 晋升 severity
        if severity_rank(event.severity) > severity_rank(existing.severity):
            existing.severity = event.severity
        return existing

    # Step 3: 检查机柜聚合
    if event.severity == "critical" and event.rack:
        rack_incident = await _check_rack_aggregation(db, event)
        if rack_incident:
            map_event_to_incident(rack_incident, event)
            return rack_incident

    # Step 4: 创建新 Incident
    incident = create_incident(event)
    return incident
```

**时间复杂度**: O(1) — 每个事件最多 3 次数据库查询（索引命中）

**空间复杂度**: O(1) — 无额外内存消耗

### 7.2 指纹去重算法

```python
def make_fingerprint(alert):
    """
    目标: 相同告警产生相同指纹，不同告警产生不同指纹
    输入: Alertmanager alert dict
    输出: 16 位 hex 字符串

    组成: SHA256(alertname|instance|device)[:16]
    """
    labels = alert.get("labels", {})
    raw = "|".join([
        labels.get("alertname", ""),
        labels.get("instance", ""),
        labels.get("device", ""),
    ])
    return hashlib.sha256(raw.encode()).hexdigest()[:16]
```

**碰撞概率**: 16 位 hex = 64 bit，2^32 条记录时碰撞概率约 2^-32，实际可忽略。

### 7.3 Runbook 冷却控制算法

```python
async def check_cooldown(db, runbook_id, cooldown_sec):
    """
    检查 Runbook 是否在冷却期内
    条件: 最近一次成功/待执行的执行记录距今 < cooldown_sec
    """
    cutoff = datetime.utcnow() - timedelta(seconds=cooldown_sec)
    recent = await db.execute(
        select(RunbookExecution).where(
            RunbookExecution.runbook_id == runbook_id,
            RunbookExecution.started_at >= cutoff,
            RunbookExecution.result.in_(["success", "pending"]),
        ).limit(1)
    )
    return recent.scalar_one_or_none() is not None
```

### 7.4 severity 晋升算法

```python
SEVERITY_RANK = {"critical": 3, "warning": 2, "info": 1}

def should_promote(current: str, incoming: str) -> bool:
    """判断是否需要晋升 Incident 的 severity"""
    return SEVERITY_RANK.get(incoming, 0) > SEVERITY_RANK.get(current, 0)
```

---

## 8. 配置与标签体系设计

### 8.1 统一标签规范

标签是贯穿指标、日志、告警、Incident 全链路的关联纽带。本系统采用低基数标签策略：

| 标签 | 来源 | 取值空间 | 必填 | 用途 |
|------|------|----------|------|------|
| `site` | NetBox | ≤10 | ✅ | 站点级过滤与告警路由 |
| `rack` | NetBox | ≤50 | ❌ | 机柜视角聚合 |
| `device` | NetBox | ≤200 | ✅ | 设备级定位与 Incident 聚合 |
| `service` | NetBox 自定义字段 | ≤50 | 建议 | 服务级看板与告警分组 |
| `env` | NetBox 自定义字段 | 3 (lab/test/prod) | ✅ | 环境区分 |
| `owner` | NetBox 自定义字段 | ≤20 | ❌ | 责任域与通知路由 |
| `criticality` | NetBox 自定义字段 | 3 (P1/P2/P3) | ✅ | 优先级权重 |
| `alert_class` | Prometheus Rules | 3 (resource/availability/service) | ✅ | 治理与关联分层 |

**设计约束**:
- 禁止将 `request_id`、`trace_id`、`user_id` 等高基数字段作为 Loki 标签
- Loki 仅索引以上低基数标签，高基数信息保留在日志正文

### 8.2 配置分层

```
┌──────────────────────────────────────────────────┐
│                    环境变量 (.env)                 │
│  DATABASE_URL, REDIS_URL, NETBOX_URL,            │
│  NETBOX_TOKEN, ALERTMANAGER_WEBHOOK_SECRET       │
├──────────────────────────────────────────────────┤
│                服务配置 (configs/)                 │
│  prometheus.yml, alertmanager.yml,               │
│  loki-config.yml, alloy-config.river,            │
│  grafana/provisioning/                           │
├──────────────────────────────────────────────────┤
│              规则配置 (configs/prometheus/rules/)  │
│  host_alerts.yml                                 │
├──────────────────────────────────────────────────┤
│              动态配置 (file_sd/)                   │
│  netbox_targets.json (自动生成)                    │
├──────────────────────────────────────────────────┤
│              看板配置 (grafana/dashboards/)         │
│  host-overview.json, log-overview.json,          │
│  alerts-incidents.json                           │
└──────────────────────────────────────────────────┘
```

- **环境变量**: 运行时配置，通过 Docker Compose 注入
- **服务配置**: 组件级配置，通过 bind mount 挂载为只读
- **规则配置**: 告警规则，独立文件便于版本管理
- **动态配置**: file_sd，由 FastAPI 自动生成
- **看板配置**: Grafana JSON Model，provisioning 自动加载

### 8.3 告警治理规则

#### 分组策略

```yaml
group_by: ["alertname", "site", "service", "device"]
```

- 同一告警名 + 同站点 + 同服务 + 同设备的告警聚合为一组
- 减少通知数量，将相关告警合并展示

#### 抑制策略

| 编号 | 源告警 | 目标告警 | 条件 | 目的 |
|------|--------|----------|------|------|
| 1 | InstanceDown | resource 类 | 同 device + site | 节点宕机时抑制资源告警 |
| 2 | critical | warning | 同 alertname + device | 高级别抑制低级别 |

#### 路由策略

```yaml
routes:
  - match: {severity: critical}
    receiver: fastapi-webhook
    continue: true     # 同时发给 default
  - match: {severity: warning}
    receiver: fastapi-webhook
```

- critical: 发给 FastAPI + 外部通知
- warning: 仅发给 FastAPI

---

## 9. 部署架构实现

### 9.1 Docker Compose 编排

10 个服务按依赖关系分层启动：

```
Layer 0 (无依赖):
├── postgres      ─ PostgreSQL 16
├── redis         ─ Redis 7
├── prometheus    ─ Prometheus 2.51.0
├── alertmanager  ─ Alertmanager 0.27.0
├── loki          ─ Loki 3.0.0
└── node-exporter ─ Node Exporter 1.7.0

Layer 1 (依赖 Layer 0):
├── netbox        ─ 依赖 postgres + redis
├── alloy         ─ 依赖 loki
└── grafana       ─ 依赖 prometheus + loki

Layer 2 (依赖 Layer 1):
└── app (FastAPI) ─ 依赖 postgres + redis + netbox
```

### 9.2 卷与持久化

| 卷名 | 挂载服务 | 内容 | 备份优先级 |
|------|----------|------|------------|
| `pg_data` | postgres | 数据库文件 | **高** |
| `redis_data` | redis | 缓存数据 | 低 |
| `netbox_media` | netbox | 上传文件 | 中 |
| `prometheus_data` | prometheus | 时序数据 | 中 |
| `alertmanager_data` | alertmanager | 静默/状态 | 低 |
| `grafana_data` | grafana | 看板/用户 | **高** |
| `loki_data` | loki | 日志数据 | 低 |

### 9.3 网络拓扑

所有服务在 `monitor_net` bridge 网络内互通，通过服务名（DNS）互相访问。

**bind mount 一览**:

| 宿主机路径 | 容器路径 | 服务 | 模式 |
|------------|----------|------|------|
| `./configs/prometheus/` | `/etc/prometheus/` | prometheus | ro |
| `./configs/prometheus/file_sd/` | `/etc/prometheus/file_sd/` | prometheus | rw |
| `./configs/alertmanager/` | `/etc/alertmanager/` | alertmanager | ro |
| `./configs/grafana/provisioning/` | `/etc/grafana/provisioning/` | grafana | ro |
| `./configs/grafana/dashboards/` | `/var/lib/grafana/dashboards/` | grafana | ro |
| `./configs/loki/` | `/etc/loki/` | loki | ro |
| `./configs/alloy/` | `/etc/alloy/` | alloy | ro |
| `./app/` | `/app/app/` | app | ro |
| `./runbooks/` | `/app/runbooks/` | app | ro |
| `./configs/prometheus/file_sd/` | `/app/configs/prometheus/file_sd/` | app | rw |

注意: `file_sd` 目录同时挂载到 prometheus (读) 和 app (写)，实现配置共享。

### 9.4 FastAPI 应用镜像构建

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ ./app/
COPY runbooks/ ./runbooks/
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
```

**构建上下文**: 项目根目录

**COPY 路径说明**:
- `COPY app/ ./`: 将本地 `app/` 目录内容复制到 `/app/`，包含 `requirements.txt` 和 `app/` 子包
- 最终结构: `/app/app/main.py` → `uvicorn app.main:app` ✅

---

## 10. 测试与验证

### 10.1 测试策略

| 测试类型 | 工具 | 覆盖范围 |
|----------|------|----------|
| 单元测试 | pytest | 指纹生成、severity 晋升、冷却检查 |
| 集成测试 | httpx + ASGI | 全部 25 个 API 端点 |
| 端到端测试 | 自定义脚本 | Alertmanager → Incident → Runbook 全链路 |
| 配置验证 | yaml/json 解析 | 所有配置文件语法正确性 |

### 10.2 集成测试覆盖

测试脚本 `tests/run_tests.py` 覆盖 8 个测试组、73 个检查点：

| 组 | 测试数 | 覆盖内容 |
|----|--------|----------|
| 数据库初始化 | 1 | 8 张表创建 |
| Runbook 种子 | 6 | 3 个预置 Runbook 的字段验证 |
| Model CRUD | 7 | AssetCache / RawAlert / NormalizedEvent 增删查 |
| Incident 引擎 | 6 | 创建、合并、抑制、确认、解决 |
| 事件处理器 | 6 | Webhook 处理、幂等性、resolved 处理 |
| Runbook 引擎 | 6 | 执行、stdout 捕获、冷却控制 |
| file_sd 生成 | 7 | JSON 生成、标签完整性 |
| HTTP 端点 | 34 | GET/POST 全部端点、鉴权、错误码 |

### 10.3 验收指标达成情况

| 验收项 | 指标 | 实现状态 |
|--------|------|----------|
| NetBox 新建设备 → Prometheus 自动发现 | 发现周期内加载 | ✅ file_sd 30s 刷新 |
| Grafana 查询 Prometheus + Loki | 3 个看板 | ✅ Host/Log/Alert 看板 |
| Alertmanager 抑制次生告警 | InstanceDown 抑制 resource | ✅ inhibit_rules 配置 |
| FastAPI 接收 Webhook → 生成 Incident | normalized_event + incident | ✅ 全链路实现 |
| 3 个 Runbook 执行与记录 | 服务重启/诊断/日志清理 | ✅ 含冷却/超时/重试 |
| 处置结果写入数据库 | runbook_execution 表 | ✅ stdout/stderr/exit_code |

### 10.4 已知限制

| 限制 | 说明 | 后续演进 |
|------|------|----------|
| file_sd 非实时 | 最大延迟 345s | 升级为 http_sd |
| 单机 Loki | 无高可用 | 后期扩展为集群 |
| Runbook 仅本地执行 | 不支持远程 SSH | 增加 Ansible 集成 |
| 无多租户权限 | 所有 API 无认证 | 增加 RBAC |
| NetBox Journal 回写未实现 | 预留接口 | Phase 2 实现 |

---

> **文档维护**: 本文档与代码实现同步更新。  
> **代码仓库**: https://github.com/Tiankaixuan/ops-system  
> **最后更新**: 2026-04-19
