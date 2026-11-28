# ERP 智能采购助手

> 基于 **DeepAgents + LangGraph + MCP** 的摩托车零部件采购助手。  
> 核心不是“聊天”，而是用 **Harness Engineering** 把 LLM 管成一个可控、可审批、可恢复的采购执行系统。

---

## 目录

- [项目简介](#项目简介)
- [核心能力](#核心能力)
- [系统架构](#系统架构)
- [技术栈](#技术栈)
- [Harness 设计](#harness-设计)
- [多 Agent 与工具](#多-agent-与工具)
- [HITL 人工介入](#hitl-人工介入)
- [Docker 安全沙箱](#docker-安全沙箱)
- [上下文与记忆](#上下文与记忆)
- [流式交互](#流式交互)
- [目录结构](#目录结构)
- [快速开始](#快速开始)
- [配置说明](#配置说明)
- [API 与 SSE](#api-与-sse)
- [测试与评估](#测试与评估)
- [安全与生产化](#安全与生产化)
- [常见问题](#常见问题)
- [相关文档](#相关文档)

---

## 项目简介

面向摩托车零部件采购管理场景的 AI Agent 系统。

用户可以用自然语言完成：

- 查询供应商、信用评级、供货能力
- 搜索零部件、按供应商查产品
- 查询库存、库存预警（出入库写接口默认受工具权限策略限制）
- 创建 / 修改 / 查询采购订单
- 生成图表、表格、Markdown/HTML/CSV/JSON 文档
- 在订单字段缺失或写操作前，通过 HITL 表单/审批卡确认

系统由主 Agent 负责意图识别和委派，两个子 Agent 分别处理采购分析和订单操作；工具通过 MCP 接入 ERP，代码执行放在 Docker 沙箱中，前端通过 SSE 流式展示过程和结果。

---

## 核心能力

| 能力 | 说明 |
|------|------|
| Harness 执行框架 | Planning → Executing → Review → Result，阶段状态写入 LangGraph state |
| 多 Agent 协作 | 主 Agent + procurement-analyst + procurement-order |
| MCP 工具层 | 23 个 ERP 工具，Streamable HTTP + 内部 token |
| Skills | 按需加载领域方法论，技能脚本可同步到沙箱 |
| HITL | 字段补充、通用选择、写操作审批，支持 interrupt/resume |
| Docker 沙箱 | 每用户隔离、只读文件系统、资源限额、默认断网 |
| 上下文治理 | 用户偏好注入、摘要压缩、工具结果截断、调用限额 |
| 流式交互 | SSE 推送 token/tool/interrupt/done，前端实时 Markdown 渲染 |
| 安全 | JWT、tenant/user 隔离、工具权限白名单、幂等、限流 |
| 可观测 | trace_id、token usage、阶段 trace、审批审计、Prometheus 指标 |

---

## 系统架构

```text
┌─────────────────────────────────────────────────────────────┐
│                    Frontend (Next.js :3000)                 │
│      SSE 流式对话 · HITL 表单/审批卡 · 实时 Markdown 渲染     │
└──────────────────────────────┬──────────────────────────────┘
                               │ HTTP + SSE
┌──────────────────────────────▼──────────────────────────────┐
│                   Web API (FastAPI :8000)                   │
│   chat.py (SSE) · history.py · agent_loader.py · auth       │
│   MongoDBSaver / MongoDBStore · JWT · rate limit             │
└──────────────────────────────┬──────────────────────────────┘
                               │ LangGraph
┌──────────────────────────────▼──────────────────────────────┐
│                     Agent Core (DeepAgents)                 │
│  ┌──────────────┐  ┌────────────────┐  ┌────────────────┐   │
│  │ Main Agent   │  │ procurement-   │  │ procurement-   │   │
│  │ 路由/委派    │  │ analyst        │  │ order          │   │
│  └──────┬───────┘  └───────┬────────┘  └───────┬────────┘   │
│         │                  │                   │            │
│  ┌──────▼──────────────────▼───────────────────▼────────┐   │
│  │ Middleware: 上下文/偏好/权限/摘要/熔断/限额/评审       │   │
│  └───────────────────────────────────────────────────────┘   │
│  ┌───────────────────────────────────────────────────────┐   │
│  │ Tools: 23 MCP + 11 Custom + Skills                     │   │
│  └───────────────────────────────────────────────────────┘   │
└───────────────┬───────────────────────────────┬─────────────┘
                │ MCP (Streamable HTTP)         │ Docker SDK
┌───────────────▼───────────────┐   ┌───────────▼────────────┐
│   MCP Server (FastMCP :9000)  │   │  Per-user Sandbox      │
│   suppliers / parts / orders  │   │  read-only · 限额 · 断网│
│   inventory = 23 tools        │   │  warm pool · 熔断       │
└───────────────┬───────────────┘   └────────────────────────┘
                │ REST
┌───────────────▼───────────────┐
│        Java ERP Backend       │
│        http://erp:8081        │
└───────────────────────────────┘

Storage: MongoDB（会话/checkpoint/Store/审计） + Redis（偏好队列/限流）
```

---

## 技术栈

| 层级 | 技术 | 说明 |
|------|------|------|
| LLM | DeepSeek / OpenAI 兼容模型 | 当前默认 DeepSeek，可切换，支持 fallback |
| Agent | DeepAgents + LangGraph | 状态图、checkpoint、interrupt/resume、子 Agent |
| 工具协议 | FastMCP 2 + Streamable HTTP | MCP 工具发现、Bearer token 鉴权 |
| Web | FastAPI + Uvicorn | SSE 流式响应、JWT、限流 |
| 前端 | Next.js 16 + React 19 + TailwindCSS 4 | 流式 Markdown、HITL 表单/审批卡 |
| 数据 | MongoDB + Redis | 会话/checkpoint/Store；偏好队列/限流 |
| 沙箱 | Docker SDK | 每用户容器、warm pool、资源限制 |
| 图表 | Matplotlib + Pandas | 26 种图表类型，已配置中文字体 |
| 运行环境 | Python 3.11+ / Node.js 20+ / Docker | 前后端分离 |

---

## Harness 设计

Harness 不是某一块代码，而是围绕 Agent 的运行环境：

1. **规划**：复杂任务用 `write_todos` 拆解，阶段写入 `phase`
2. **执行**：主 Agent 委派子 Agent，或调用 MCP/沙箱工具
3. **评审**：可配置 Rubric 评审；`review.enabled=false` 时关闭以节省 token
4. **恢复**：HITL 中断写入 checkpoint，用户确认后 resume
5. **约束**：工具权限、调用限额、沙箱熔断、幂等、JWT/租户隔离
6. **观测**：trace_id、token usage、阶段 trace、审批审计

核心中间件（节选）：

| 中间件 | 作用 |
|--------|------|
| `SandboxHealthMiddleware` | 沙箱健康检查、失败重建、热替换 |
| `HarnessPhaseMiddleware` | 阶段状态机、Rubric 注入 |
| `ContextInjectionMiddleware` | 按 tenant/user 注入偏好 |
| `SkillsSyncMiddleware` | 技能文件同步到沙箱 |
| `UserSkillsRestoreMiddleware` | 用户自定义技能恢复 |
| `ToolsSummarizationMiddleware` | 工具结果摘要/长度控制 |
| `ToolPolicyMiddleware` | 工具白名单、高危工具拦截 |
| `MemoryUpdateMiddleware` | 用户偏好提取与持久化 |
| `SandboxCircuitBreakerMiddleware` | 沙箱连续失败熔断 |
| `RubricMiddleware` | 结构化 Review（可配置） |
| `ModelCallLimitMiddleware` | 最大模型调用次数 |
| `ToolCallLimitMiddleware` | 最大工具调用次数 |

> DeepAgents 还内置 Summarization、Filesystem、Skills、SubAgent、TodoList、PatchToolCalls、Memory 等中间件。

---

## 多 Agent 与工具

### Agent 分工

| Agent | 职责 | 工具边界 |
|-------|------|----------|
| Main Agent | 意图识别、任务规划、委派、结果汇总 | 禁止直接调用高危写工具 |
| `procurement-analyst` | 供应商/零部件/库存/订单查询、分析、图表 | 分析类工具 |
| `procurement-order` | 订单创建/修改/状态变更/字段补充/审批 | 订单类工具 + HITL |

子 Agent 通过 YAML 配置，定义 `tools`、`interrupt_on`、系统提示和上下文协议：

```text
src/agent/subagents/configs/
├── procurement_analyst.yaml
└── procurement_order.yaml
```

### MCP 工具：23 个

| 模块 | 数量 | 示例 |
|------|------|------|
| suppliers | 5 | `supplier_query`、`supplier_page`、`supplier_get` |
| parts | 5 | `part_search`、`part_query`、`part_page` |
| orders | 7 | `order_create`、`order_update`、`order_page`、`order_get` |
| inventory | 6 | `inventory_warning`、`inventory_page`、`inventory_check` |

### 自定义工具：11 个

```text
generate_chart          # 26 种图表
web_search              # 网络搜索
web_fetch               # URL 抓取
install_skill           # 安装 Skill
request_order_info      # 订单字段补充中断
request_user_input      # 通用选择/补充中断
download_sandbox_file   # 沙箱文件下载/图片内联
list_sandbox_files      # 沙箱文件列表
generate_document       # Markdown/HTML/CSV/JSON
generate_table_report   # 表格报告
load_skill              # 按需加载 Skill
```

### MCP 连接

- 默认传输：`streamable-http`
- 地址：`http://127.0.0.1:9000/mcp`
- 鉴权：`MCP_AUTH_TOKEN`，Agent → MCP 内部 Bearer token
- 工具缓存 5 分钟；连接失败指数退避重试 3 次
- 断线时 Agent 仍可对话，但 ERP 工具暂时不可用

---

## HITL 人工介入

HITL 有三类中断：

| 中断类型 | 触发 | 前端表现 |
|----------|------|----------|
| `order_info_supplement` | 订单必填字段缺失 | 中文补充表单 |
| `user_input_request` | 查不到零件、需要选方案、风险确认 | 通用结构化表单 |
| `hitl_approval` | 写订单/改状态/高危工具 | 审批卡片（批准/拒绝） |

流程：

```text
工具调用 interrupt(payload)
  → LangGraph 写入 checkpoint（thread_id）
  → Web 层转成 SSE interrupt
  → 前端渲染表单/审批卡
  → 用户提交 Command(resume=...)
  → 工具拿到用户输入，从原中断点继续
```

订单补充由 `request_order_info` 处理，提交后合并字段并重新校验；通用补充由 `request_user_input` 返回 `user_input` 给模型。

---

## Docker 安全沙箱

每个 `tenant:user` 独立沙箱容器：

| 限制 | 值 |
|------|----|
| 文件系统 | `read_only=True` |
| `/tmp` | tmpfs，默认 128M |
| 内存 | 512M |
| CPU | 1.0 |
| 网络 | 默认 `none` |
| Capability | `cap_drop=["ALL"]` |
| 系统调用 | seccomp 白名单 |
| 运行时 | 可选 gVisor（`SANDBOX_RUNTIME=runsc`） |

生命周期：

```text
WARM（预热池） → CLAIMED（绑定用户） → CACHED（Mongo 映射）
       ↓                  ↓
    自动补充            空闲/失败销毁 → 健康检查重建
```

- 预热池默认 2 个容器
- 空闲 30 分钟回收
- 连续失败触发熔断，避免 Agent 反复重试
- 文件下载、图片、图表都在用户目录下，按 tenant/user 隔离

---

## 上下文与记忆

| 类型 | 存储 | 用途 |
|------|------|------|
| 当前会话 | LangGraph state + MongoDBSaver | 消息、阶段、计划、interrupt |
| 长期偏好 | MongoDBStore | 图表类型、输出格式、币种、语言、最近查询 |
| 异步偏好 | Redis 队列 | 不阻塞主链路地合并偏好 |
| 展示消息 | MongoDB | 前端历史消息 |
| 审批审计 | MongoDB | 审批记录、租户/用户 |
| 会话列表 | MongoDB | 历史会话 CRUD |

上下文控制：

- `ContextInjectionMiddleware` 每次模型调用前追加用户上下文
- `SummarizationMiddleware` 压缩长对话
- `ToolsSummarizationMiddleware` 限制工具结果长度
- 订单/供应商/零部件分页大小受限
- `MAX_MODEL_CALLS` / `MAX_TOOL_CALLS` 控制成本

---

## 流式交互

Web 层通过 SSE 推送：

| 事件 | 说明 |
|------|------|
| `thinking` | 开始/结束思考 |
| `phase` | planning / executing / reviewing / done |
| `todo_update` | 任务清单更新 |
| `token` | 模型增量文本 |
| `tool_start` / `tool_args` / `tool_result` / `tool_end` | 工具生命周期 |
| `interrupt` | HITL 中断 |
| `review_result` / `revision` | 评审结果/修订 |
| `done` | 完成或中断结束 |
| `error` | 错误 |

前端：

- `useTypewriter` 约 33ms 节流，保留打字机效果
- `MarkdownContent` 实时 `react-markdown` 渲染
- `remark-gfm` 支持表格，`remark-breaks` 保留换行
- `normalizeMarkdown` 修复标题粘连、重复分隔行、表格行间空行

---

## 目录结构

```text
ERP-AGENT/
├── frontend/                         # Next.js 前端
│   └── src/
│       ├── app/                      # App Router
│       ├── components/               # chat / interrupt / sidebar
│       ├── hooks/                    # useChat / useSSE / useTypewriter
│       └── lib/                      # API / SSE 解析 / Markdown 归一化
│
├── src/
│   ├── agent/
│   │   ├── main_agent.py             # Agent 组装入口
│   │   ├── harness.py                # 阶段状态机 / Rubric
│   │   ├── harness_config.yaml       # Harness DSL 配置
│   │   ├── middleware_config.py      # 子 Agent 中间件
│   │   ├── config.py                 # 全局配置
│   │   ├── middlewares/              # 自定义中间件
│   │   ├── tools/                    # 自定义工具 + MCP 客户端
│   │   ├── subagents/configs/        # 子 Agent YAML
│   │   ├── backends/                 # Docker 沙箱
│   │   └── memory/                   # 系统提示 + AGENTS.md
│   ├── api_view/                     # FastAPI Web 层
│   │   ├── web_main.py
│   │   ├── agent_loader.py
│   │   ├── mongodb_store.py
│   │   └── api/                      # chat / history
│   ├── mcp_server/                   # FastMCP + 23 个 ERP 工具
│   └── skills/                       # Skill 文件与脚本
│
├── tests/                            # pytest
├── evals/                            # Agent 回归用例
├── k8s/                              # K8s 部署清单
├── docs/                             # 项目文档
├── Dockerfile                        # Web
├── Dockerfile.mcp                    # MCP
├── Dockerfile.sandbox                # 沙箱镜像
├── docker-compose.yml
├── .env.example
└── requirements.txt
```

---

## 快速开始

### 环境要求

- Python 3.11+
- Node.js 20+
- Docker Desktop / Docker Engine
- MongoDB 6+、Redis 6+（可用 Docker Compose）
- 可用的 LLM API Key
- 可访问的 ERP 后端

### 方式一：Docker Compose（推荐后端）

```bash
# 1. 准备配置
cp .env.example .env
# Windows PowerShell: Copy-Item .env.example .env

# 2. 至少修改这些配置
# JWT_SECRET / MCP_AUTH_TOKEN / LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
# ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

# 3. 构建沙箱镜像（必须先做）
docker build -f Dockerfile.sandbox -t erp-sandbox-runtime:latest .

# 4. 启动 Mongo / Redis / MCP / Web
docker compose up -d --build

# 5. 检查
docker compose ps
curl http://localhost:8000/health
```

Compose 启动的是**后端栈**，前端仍需单独启动：

```bash
cd frontend
npm install
npm run dev
```

访问 `http://localhost:3000`。

> `web` 服务挂载了 Docker socket，用于创建用户沙箱。生产环境不要直接暴露 Docker socket，建议使用独立沙箱服务或 K8s Job。

### 方式二：本地开发

```bash
# 1. 安装依赖
pip install -r requirements.txt
cd frontend && npm install && cd ..

# 2. 启动基础服务（Mongo + Redis）
docker compose up -d mongo redis

# 3. 构建沙箱镜像
docker build -f Dockerfile.sandbox -t erp-sandbox-runtime:latest .

# 4. 配置 .env（本地地址）
# MONGODB_URI=mongodb://127.0.0.1:27017
# REDIS_URL=redis://127.0.0.1:6379/0
# MCP_SERVER_URL=http://127.0.0.1:9000
# MCP_TRANSPORT=streamable-http

# 5. 启动 MCP（先于 Web）
python -m src.mcp_server.server_main

# 6. 启动 Web
python -m uvicorn src.api_view.web_main:app --host 127.0.0.1 --port 8000

# 7. 启动前端（新终端）
cd frontend
npm run dev
```

启动顺序：

```text
MongoDB / Redis → Docker 沙箱镜像 → MCP(:9000) → Web(:8000) → Frontend(:3000)
```

MCP 必须在 Web 之前启动，因为 Agent 初始化时会拉取 MCP 工具列表。

---

## 配置说明

主要环境变量：

| 变量 | 说明 |
|------|------|
| `APP_ENV` | 运行环境，生产用 `prod` |
| `AUTH_MODE` | `jwt` / 开发模式 |
| `JWT_SECRET` | JWT 签名密钥，必须改 |
| `JWT_TTL_SECONDS` | token 有效期 |
| `ALLOWED_ORIGINS` | 前端 CORS 白名单 |
| `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` | 主模型配置 |
| `LLM_FALLBACK_*` | 可选备用模型 |
| `MAX_MODEL_CALLS` / `MAX_TOOL_CALLS` | 单次任务调用上限 |
| `MONGODB_URI` / `MONGODB_DB_NAME` | MongoDB |
| `REDIS_URL` | Redis 偏好队列/限流 |
| `MCP_SERVER_URL` | MCP 地址 |
| `MCP_TRANSPORT` | 默认 `streamable-http` |
| `MCP_STREAMABLE_PATH` | 默认 `/mcp` |
| `MCP_AUTH_TOKEN` | Web → MCP 内部 token |
| `SANDBOX_MODE` | 默认 `managed` |
| `SANDBOX_IMAGE` | 默认 `erp-sandbox-runtime:latest` |
| `SANDBOX_READ_ONLY` | 默认 `true` |
| `SANDBOX_NETWORK_MODE` | 默认 `none` |
| `SANDBOX_WARM_POOL_SIZE` | 预热容器数，默认 2 |
| `SANDBOX_IDLE_TIMEOUT_MIN` | 空闲回收时间 |
| `SANDBOX_RUNTIME` | 留空为 runc，`runsc` 为 gVisor |
| `RATE_LIMIT_RPM` / `RATE_LIMIT_BURST` | 限流 |
| `IDEMPOTENCY_REQUIRED` | 写接口幂等 |
| `SEARCH_*` / `DASHSCOPE_API_KEY` | web_search 搜索网关 |

不要提交真实 `.env`；仓库只保留 `.env.example`。

前端可选配置 `frontend/.env.local`：

```bash
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api
```

如果前端使用 `localhost:3000`，`.env` 的 `ALLOWED_ORIGINS` 也要包含 `http://localhost:3000`；使用 `127.0.0.1:3000` 时同理。

### 获取测试 JWT

```bash
# 方式一：开发接口
curl -X POST "http://localhost:8000/api/auth/dev-token?tenant_id=default&user_id=user-001&username=测试用户"

# 方式二：本地生成
python -c "from src.api_view.security import create_token; print(create_token('default','user-001','测试用户', ttl_seconds=86400))"
```

前端登录页粘贴 `Bearer` token 即可。`/api/auth/dev-token` 仅用于本地联调，生产环境请接入正式登录体系。

---

## API 与 SSE

### REST API

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/chat/stream` | SSE 流式对话 |
| POST | `/api/chat/{thread_id}/resume` | HITL 中断恢复 |
| GET | `/api/chat/{thread_id}/state` | 查询线程状态/中断 |
| GET | `/api/chat/{thread_id}/history` | 对话历史 |
| GET | `/api/history` | 当前用户会话列表 |
| GET | `/api/history/{thread_id}/messages` | 指定会话消息 |
| DELETE | `/api/history/{thread_id}` | 删除会话/checkpoint |
| GET | `/api/download/{filename}?token=` | 下载生成文件 |
| POST | `/api/auth/dev-token` | 本地测试 JWT |
| GET | `/health` | 健康检查 |
| GET | `/ready` | 依赖就绪检查 |
| GET | `/metrics` | Prometheus 指标 |

### SSE 事件示例

```text
event: token
data: {"content":"正在查询供应商...","source":"main"}

event: tool_start
data: {"name":"supplier_page","id":"call_1"}

event: interrupt
data: {"interrupt_type":"order_info_supplement","missing_fields":["supplierId"], ...}

event: done
data: {"thread_id":"...","interrupted":true}
```

---

## 测试与评估

```bash
# 后端单测
python -m pytest -q

# 静态评估（不调用模型）
python evals/run_eval.py

# 真实回归（需要 LLM + MCP + Mongo）
python evals/run_eval.py --live

# 前端类型检查
cd frontend
npx tsc --noEmit

# compose 配置检查
docker compose config
```

当前测试覆盖：工具策略、安全、幂等、限流、偏好、schema、核心链路。  
`evals/` 提供基础回归用例，后续可扩展成功率、工具选择准确率、延迟和 token 指标。

---

## 安全与生产化

已实现：

- JWT 鉴权，tenant/user 绑定
- 主 Agent 禁止直接调用高危写工具
- 子 Agent 工具白名单
- 订单写操作 HITL 审批
- 幂等键 + 前端防重复提交
- 沙箱只读、资源限制、默认断网、cap-drop、seccomp
- MCP 内部 token
- 下载接口 token 鉴权 + tenant/user 目录隔离
- 限流、调用上限、熔断
- 结构化日志、trace、metrics

生产化注意事项：

- 生产环境关闭 `/api/auth/dev-token` 或接入正式登录
- 不要向业务容器暴露 Docker socket，改用独立沙箱服务/K8s Job
- 多副本部署时，SandboxManager 是进程内单例，需要分布式锁/粘性路由/独立预热池
- SSE 当前是普通流，断线重连/事件回放可按需扩展
- 未启用 gVisor 时，容器隔离强度有限
- eval 集仍偏小，建议接入真实任务回放与人工标注

---

## 常见问题

**1. 前端 401 / CORS 报错**

- 确认 `ALLOWED_ORIGINS` 包含当前前端地址
- 使用 `http://localhost:3000` 时，白名单也写 `http://localhost:3000`
- 确认请求头带 `Authorization: Bearer <JWT>`

**2. MCP 启动后 Agent 没有 ERP 工具**

- 确认 MCP 在 Web 之前启动
- 检查 `MCP_SERVER_URL`、`MCP_TRANSPORT`、`MCP_STREAMABLE_PATH`
- 检查 `MCP_AUTH_TOKEN` 两端一致
- 访问 `http://localhost:9000/mcp` 确认服务存活

**3. 订单创建一直转圈**

- 确认后端识别 `__interrupt__` / `interrupts`
- 确认前端读取的是平铺的 interrupt 字段，不是 `event.data`
- 检查审批卡/补充表单是否渲染
- 用户提交后必须走 `resume`，同一 `thread_id` 不要新建会话

**4. 沙箱创建失败**

- 确认 Docker Desktop/Engine 正常运行
- 确认已构建 `erp-sandbox-runtime:latest`
- Compose 部署时确认挂载了 `/var/run/docker.sock`
- 查看 Web 日志中的 sandbox 错误

**5. 图片中文变方块**

- 重新构建沙箱镜像：

```bash
docker build -f Dockerfile.sandbox -t erp-sandbox-runtime:latest .
```

- 镜像内已安装 `fonts-wqy-microhei` 并配置 `/etc/matplotlibrc`
- 旧容器不会自动使用新镜像，需要删除旧沙箱容器后重建

**6. 流式输出时表格/标题显示异常**

- 前端依赖 `remark-gfm`、`remark-breaks` 和 `normalizeMarkdown`
- 检查是否绕过了 `MarkdownContent`
- 表格在分隔行到达前短暂显示文本是正常现象

---

## 相关文档

- [后端开发指南](./PYTHON_BACKEND_GUIDE.md)
- [项目面试准备（简历 + 高频问答）](./docs/项目面试准备.md)
- [K8s 部署说明](./k8s/README.md)

---

## 说明

本项目用于学习、演示和二次开发。涉及真实 ERP 写操作时，请务必配置 JWT、HITL 审批、幂等和沙箱隔离，不要直接把模型接到生产写接口上。
