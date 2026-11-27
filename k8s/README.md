# ERP-AGENT K8s 部署说明

## 组件
- `mongo`：会话/偏好/幂等/审批审计
- `redis`：异步偏好队列
- `mcp`：ERP MCP 网关（Streamable HTTP）
- `web`：FastAPI + Agent（带 DinD sidecar 创建沙箱）
- `gvisor-runtimeclass`：gVisor 运行时（需节点预装 runsc）

## 部署
```bash
# 1) 构建并推送镜像（替换 registry.example.com）
docker build -f Dockerfile -t registry.example.com/erp-agent-web:latest .
docker build -f Dockerfile.mcp -t registry.example.com/erp-agent-mcp:latest .
docker build -f Dockerfile.sandbox -t registry.example.com/erp-sandbox-runtime:latest .
docker push registry.example.com/erp-agent-web:latest
docker push registry.example.com/erp-agent-mcp:latest
docker push registry.example.com/erp-sandbox-runtime:latest

# 2) 配置 secret（不要提交真实值）
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/secret.example.yaml   # 或替换为 External Secrets
kubectl apply -f k8s/configmap.yaml
kubectl apply -f k8s/download-pvc.yaml
kubectl apply -f k8s/mongo.yaml
kubectl apply -f k8s/redis.yaml
kubectl apply -f k8s/mcp.yaml
kubectl apply -f k8s/web.yaml
kubectl apply -f k8s/ingress.yaml

# 3) 可选：gVisor
kubectl apply -f k8s/gvisor-runtimeclass.yaml
```

## 重要说明
1. **沙箱**：`web.yaml` 用 `docker:24-dind` sidecar 让现有 Docker SDK 创建用户沙箱，属于**过渡方案**。DinD 需要 privileged，安全等级低于 gVisor/microVM。生产建议把沙箱替换为独立 `sandbox-agent` 服务，并把沙箱 Pod 设置 `runtimeClassName: gvisor`。
2. `SANDBOX_IMAGE` 必须是 **DinD 内可拉取** 的镜像地址（先 push 到仓库）。
3. `SANDBOX_NETWORK_MODE=none` 时 web-scraper 等需要联网的技能不可用；需要联网时改为白名单代理或单独的网络出口。
4. 前端生产必须使用 JWT：登录后写入 `localStorage.erp_agent_token`；`ALLOWED_ORIGINS` 改成真实域名。
5. MCP/Sandbox 的 trace 已透传（`X-Request-Id`），可在日志中按 trace 检索。
