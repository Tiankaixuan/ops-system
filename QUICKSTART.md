# 快速部署指南 (Windows Quick Start)

## 前置条件

- Windows 10/11 + Docker Desktop (WSL2 后端)
- 项目位于 `D:\unified-monitoring-platform`

## 三步启动

### 1. 配置

```powershell
cd D:\unified-monitoring-platform
copy .env.example .env
notepad .env
# 修改 ALERTMANAGER_WEBHOOK_SECRET 为随机字符串
```

### 2. 启动

```powershell
docker compose pull              # 拉取镜像 (首次 5-15 分钟)
docker compose up -d --build     # 构建 + 启动
```

### 3. 验证

```powershell
curl http://localhost:8080/health
# 期望: "status": "healthy"
```

## 访问地址

| 服务 | 地址 | 账号 |
|------|------|------|
| **FastAPI** | http://localhost:8080/docs | — |
| **Grafana** | http://localhost:3000 | admin / admin123 |
| **Prometheus** | http://localhost:9090 | — |
| **NetBox** | http://localhost:8000 | admin / admin123 |

## 测试告警

```powershell
$secret = "你设置的密钥"
curl -X POST http://localhost:8080/hooks/alertmanager `
  -H "Authorization: Bearer $secret" `
  -H "Content-Type: application/json" `
  -d '{"version":"4","status":"firing","alerts":[{"status":"firing","labels":{"alertname":"TestAlert","alert_class":"resource","severity":"warning","device":"test-01","site":"lab"},"annotations":{"summary":"test"},"startsAt":"2026-01-01T00:00:00Z","fingerprint":"test-001"}]}'

# 查看 Incident
curl http://localhost:8080/incidents
```

## 常用命令

```powershell
docker compose ps                    # 状态
docker compose logs -f app          # 日志
docker compose restart app          # 重启
docker compose down                  # 停止
```

## 出问题了?

```powershell
docker compose logs --tail=50 app
docker compose logs --tail=50 prometheus
```

详细文档 → [DEPLOYMENT.md](DEPLOYMENT.md)
