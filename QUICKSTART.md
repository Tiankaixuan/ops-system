# 快速部署指南 (Quick Start)

## 一句话部署

```bash
cd unified-monitoring-platform && cp .env.example .env && bash deploy.sh && docker compose up -d --build
```

## 三步走

### 1. 准备环境

```bash
# 确认 Docker 可用
docker --version          # 需要 24.0+
docker compose version    # 需要 V2
```

### 2. 配置 & 启动

```bash
# 复制环境变量模板
cp .env.example .env

# 修改 webhook 密钥 (必须)
# 编辑 .env 中的 ALERTMANAGER_WEBHOOK_SECRET
# 编辑 configs/alertmanager/alertmanager.yml 中对应的 credentials

# 预检
bash deploy.sh

# 拉取镜像 + 构建 + 启动
docker compose up -d --build
```

### 3. 验证

```bash
# 等待 3-5 分钟后检查
curl -s http://localhost:8080/health | python3 -m json.tool
# 期望: "status": "healthy"
```

## 访问地址

| 服务 | 地址 | 账号 |
|------|------|------|
| **FastAPI** | http://localhost:8080/docs | — |
| **Grafana** | http://localhost:3000 | admin / admin123 |
| **Prometheus** | http://localhost:9090 | — |
| **NetBox** | http://localhost:8000 | admin / admin123 |

## 验证告警链路

```bash
# 发送测试告警
curl -X POST http://localhost:8080/hooks/alertmanager \
  -H "Authorization: Bearer $(grep ALERTMANAGER_WEBHOOK_SECRET .env | cut -d= -f2)" \
  -H "Content-Type: application/json" \
  -d '{"version":"4","status":"firing","alerts":[{"status":"firing","labels":{"alertname":"TestAlert","alert_class":"resource","severity":"warning","device":"test-01","site":"lab"},"annotations":{"summary":"test"},"startsAt":"2026-01-01T00:00:00Z","fingerprint":"test-001"}]}'

# 查看生成的 Incident
curl http://localhost:8080/incidents
```

## 常用命令

```bash
docker compose ps                    # 查看状态
docker compose logs -f app          # 查看应用日志
docker compose restart app          # 重启应用
docker compose down                  # 停止所有
docker compose down -v              # 停止并清数据 (危险)
```

## 出问题了?

```bash
# 快速诊断
docker compose logs --tail=50 app
docker compose logs --tail=50 prometheus
curl http://localhost:8080/health
```

详细文档见 → [DEPLOYMENT.md](DEPLOYMENT.md)
