"""
核心 SSE 流式对话 + 中断检测 + 中断恢复 + 展示消息持久化

关键设计：
- 双模式流: stream_mode=["messages", "values"], subgraphs=True
- 输出格式: (namespace, mode, data) 三元组
- 中断检测在 messages 处理之前（values 流优先）
- display_messages 实时累积（用户消息 + 助手回复 + 工具调用）
- SSE 事件协议: token / tool_start / tool_args / tool_result / tool_end / interrupt / done
"""
import json
import uuid
from typing import AsyncGenerator
from datetime import datetime

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from langgraph.types import Command

from ..agent_loader import agent_loader
from ..security import Identity, apply_dev_identity, get_identity
from ..rate_limit import rate_limit_dependency
from ...agent.schema import ChatRequest, ResumeRequest, SSEEvent
from ...agent.log_utils import web_logger
from ...agent.observability import (
    bind_identity,
    current_trace_id,
    record_llm_usage,
    record_tool_call,
)
from ...agent.config import LLM_MODEL

router = APIRouter(prefix="/api/chat", tags=["chat"])


def sse_event(event: str, data: dict) -> str:
    """格式化 SSE 事件（严格遵循 event:/data: 协议，使用 SSEEvent 结构）"""
    payload = SSEEvent(event=event, data=data)
    return (
        f"event: {payload.event}\n"
        f"data: {json.dumps(payload.data, ensure_ascii=False)}\n\n"
    )


def _is_internal_namespace(namespace) -> bool:
    """评审器/评分器所在的子图 namespace（内部流程，不应展示给用户）。"""
    ns = str(namespace or "").lower()
    return "rubric" in ns or "grader" in ns


def _is_internal_token(token, content: str) -> bool:
    """判断消息是否来自评审器内部（GraderResponse / grader 反馈文本）。"""
    name = str(getattr(token, "name", "") or "").lower()
    if "grader" in name or "rubric" in name:
        return True
    if isinstance(content, str):
        head = content.lstrip()[:200]
        if head.startswith("A grader reviewed your work") or "Grader feedback:" in head:
            return True
    return False


# Harness 阶段 → 前端展示文案
PHASE_LABELS = {
    "planning": "📝 规划中",
    "executing": "⚙️ 执行中",
    "reviewing": "🔍 审查中",
    "result": "📊 已完成",
    "thinking": "💭 思考中",
}


async def stream_chat_response(
    message: str,
    thread_id: str,
    user_id: str = "default_user",
    username: str = "用户",
    resume_data: dict = None,
    tenant_id: str = "default",
    agent=None,
    trace_id: str = "",
) -> AsyncGenerator[str, None]:
    """
    核心流式响应生成器

    双流模式（subgraphs=True 时输出为 3-tuple）：
    - (namespace, "values", data): 检测中断（interrupts 字段）
    - (namespace, "messages", data): 逐 token 输出 + 工具调用事件

    消息累积：
    - 实时将 assistant 回复追加到 display_messages
    - 流结束后持久化到 MongoDB
    """
    # 绑定请求身份/追踪（StreamingResponse 可能在独立 task 中执行）
    bind_identity(tenant_id, user_id, trace_id or current_trace_id())

    # 按 (tenant, user) 获取独立 Agent（正常路径由 endpoint 预先创建并传入）
    if agent is None:
        entry = await agent_loader.get_agent(tenant_id, user_id, username)
        agent = entry["agent"]
    sandbox_token = agent_loader.activate(tenant_id, user_id)

    # 携带租户/用户身份：ContextInjection/MemoryUpdate 中间件据此加载/保存偏好
    config = agent_loader.create_config(
        thread_id, user_id=user_id, username=username, tenant_id=tenant_id
    )

    # 加载已有消息（恢复场景）或初始化
    if resume_data:
        display_messages = await agent_loader.get_display_messages(thread_id, tenant_id)
        current_input = Command(resume=resume_data)
    else:
        display_messages = await agent_loader.get_display_messages(thread_id, tenant_id)
        display_messages.append({
            "id": str(uuid.uuid4()),
            "role": "user",
            "content": message,
            "timestamp": datetime.now().isoformat(),
        })
        current_input = {"messages": [{"role": "user", "content": message}]}

    # 当前助手消息累积缓冲
    assistant_content = ""
    usage_prompt = 0
    usage_completion = 0
    tool_calls_buffer = []
    thinking_emitted = False
    phase = "thinking"  # 当前阶段: thinking → planning → executing → reviewing → result
    last_phase = "thinking"  # 上次已发射的阶段（去重）
    last_todos_sig = None  # 上次已发射的 todo 列表签名（去重）
    harness_trace: list = []  # Harness 阶段流转 trace（P3 可观测）
    # 评审未通过后，等「修订稿真正开始输出」时再丢弃上一版草稿；
    # 避免最后一次评审未通过但没有新稿时把内容清空导致丢回复。
    pending_revision = False
    revision_payload: dict | None = None

    try:
        # 发射“深度思考”事件（前端展示思考动画）
        yield sse_event("thinking", {"status": "start"})

        async for namespace, chunk_type, chunk in agent.astream(
            input=current_input,
            config=config,
            stream_mode=["messages", "values", "custom"],
            subgraphs=True,
        ):
            # ===== 中断检测 + 结构化 Harness 状态读取（必须在 messages 处理之前）=====
            if chunk_type == "values":
                if isinstance(chunk, dict):
                    # --- 结构化阶段流转（来自 HarnessPhaseMiddleware 写入的 state.phase）---
                    new_phase = chunk.get("phase")
                    if new_phase and new_phase != last_phase:
                        last_phase = new_phase
                        phase = new_phase
                        label = PHASE_LABELS.get(new_phase, new_phase)
                        harness_trace.append({
                            "type": "phase",
                            "phase": new_phase,
                            "label": label,
                            "timestamp": datetime.now().isoformat(),
                        })
                        yield sse_event("phase", {
                            "phase": new_phase,
                            "label": label,
                        })

                    # --- 结构化 todo 列表（来自 TodoListMiddleware 的 write_todos 状态）---
                    todos = chunk.get("todos")
                    if todos is not None:
                        todos_sig = json.dumps(todos, ensure_ascii=False, sort_keys=True)
                        if todos_sig != last_todos_sig:
                            last_todos_sig = todos_sig
                            plan_items = [
                                {
                                    "id": f"todo-{i}",
                                    "content": t.get("content", ""),
                                    "status": t.get("status", "pending"),
                                }
                                for i, t in enumerate(todos)
                            ]
                            if plan_items:
                                yield sse_event("todo_update", {
                                    "phase": "planning",
                                    "todos": plan_items,
                                })

                    # --- 中断检测（兼容 LangGraph __interrupt__ 与子图中断）---
                    raw_interrupts = (
                        chunk.get("interrupts")
                        or chunk.get("__interrupt__")
                        or []
                    )
                    if raw_interrupts and not isinstance(raw_interrupts, (list, tuple)):
                        raw_interrupts = [raw_interrupts]

                    if raw_interrupts:
                        for interrupt_item in raw_interrupts:
                            interrupt_value = (
                                interrupt_item.value
                                if hasattr(interrupt_item, "value")
                                else interrupt_item
                            )
                            if not isinstance(interrupt_value, dict):
                                continue

                            if interrupt_value.get("type") == "order_info_request":
                                yield sse_event("interrupt", {
                                    "interrupt_type": "order_info_supplement",
                                    "missing_fields": interrupt_value.get("missing_fields", []),
                                    "message": interrupt_value.get("message", ""),
                                    "extracted_data": interrupt_value.get("current_data", {}),
                                })
                                continue

                            if interrupt_value.get("type") == "user_input_request":
                                yield sse_event("interrupt", {
                                    "interrupt_type": "user_input_request",
                                    "title": interrupt_value.get("title", "请补充信息"),
                                    "description": interrupt_value.get("description", ""),
                                    "fields": interrupt_value.get("fields", []),
                                })
                                continue

                            # HITL 审批（deepagents HumanInTheLoopMiddleware）
                            action_requests = interrupt_value.get("action_requests")
                            first_action = {}
                            if isinstance(action_requests, list) and action_requests:
                                first_action = action_requests[0] if isinstance(action_requests[0], dict) else {}
                            elif isinstance(action_requests, dict):
                                first_action = action_requests

                            tool_name = (
                                first_action.get("name")
                                or first_action.get("tool")
                                or interrupt_value.get("tool_name")
                                or ""
                            )
                            tool_args = (
                                first_action.get("args")
                                or first_action.get("arguments")
                                or interrupt_value.get("tool_args")
                                or first_action
                                or interrupt_value
                            )
                            yield sse_event("interrupt", {
                                "interrupt_type": "hitl_approval",
                                "tool_name": tool_name,
                                "tool_args": tool_args,
                                "order_data": tool_args,
                            })

                        # 保存当前累积的消息
                        if assistant_content:
                            display_messages.append({
                                "id": str(uuid.uuid4()),
                                "role": "assistant",
                                "content": assistant_content,
                                "toolCalls": tool_calls_buffer,
                                "timestamp": datetime.now().isoformat(),
                            })
                        await agent_loader.save_display_messages(thread_id, display_messages, tenant_id=tenant_id, user_id=user_id)
                        await agent_loader.save_harness_trace(thread_id, harness_trace, tenant_id=tenant_id)
                        yield sse_event("done", {"thread_id": thread_id, "interrupted": True})
                        return
                continue

            # ===== Custom 流处理（评审器等中间件的结构化事件）=====
            if chunk_type == "custom":
                if isinstance(chunk, dict):
                    ev_type = chunk.get("type", "")
                    if ev_type == "rubric_evaluation_start":
                        # 评审器开始 grading → 进入审查阶段
                        if phase != "reviewing":
                            phase = "reviewing"
                            last_phase = "reviewing"
                            yield sse_event("phase", {"phase": "reviewing", "label": "🔍 审查中"})
                    elif ev_type == "rubric_evaluation_end":
                        # 评审器产出结构化判定 → 发射 review_result 事件
                        review_data = {
                            "verdict": chunk.get("result", ""),
                            "explanation": chunk.get("explanation", ""),
                            "criteria": chunk.get("criteria", []),
                            "iteration": chunk.get("iteration", 0),
                        }
                        harness_trace.append({
                            "type": "review",
                            **review_data,
                            "timestamp": datetime.now().isoformat(),
                        })
                        yield sse_event("review_result", review_data)

                        # 评审未通过 → 标记待修订；等修订稿真正开始输出时再丢弃草稿
                        if review_data["verdict"] == "needs_revision":
                            pending_revision = True
                            revision_payload = {
                                "verdict": "needs_revision",
                                "iteration": review_data["iteration"],
                                "explanation": review_data["explanation"],
                            }
                continue

            # ===== Messages 流处理 =====
            if chunk_type == "messages":
                # chunk 格式: (message_chunk, metadata_dict)
                metadata = {}
                if isinstance(chunk, (list, tuple)) and len(chunk) >= 1:
                    token = chunk[0]
                    if len(chunk) >= 2 and isinstance(chunk[1], dict):
                        metadata = chunk[1]
                else:
                    token = chunk
                agent_name = str(metadata.get("lc_agent_name", "") or "")

                if token is None:
                    continue

                token_type = getattr(token, "type", "")
                content = getattr(token, "content", "")
                tool_call_chunks = getattr(token, "tool_call_chunks", None)

                # 统计 token 用量（OpenAI 兼容流式响应可能在末尾 chunk 带 usage_metadata）
                usage = getattr(token, "usage_metadata", None)
                if isinstance(usage, dict):
                    usage_prompt += int(usage.get("input_tokens") or 0)
                    usage_completion += int(usage.get("output_tokens") or 0)
                elif getattr(token, "response_metadata", None):
                    tu = (token.response_metadata or {}).get("token_usage") or {}
                    usage_prompt += int(tu.get("prompt_tokens") or 0)
                    usage_completion += int(tu.get("completion_tokens") or 0)

                # 过滤评审器内部消息（grader 反馈/评分工具），不展示给用户
                if _is_internal_namespace(namespace) or _is_internal_token(token, content):
                    continue

                # 过滤框架自动生成的会话摘要（lc_source=summarization）
                additional = getattr(token, "additional_kwargs", None) or {}
                if isinstance(additional, dict) and additional.get("lc_source") == "summarization":
                    continue
                if isinstance(content, str):
                    head = content.lstrip()
                    if head.startswith(
                        ("## SESSION INTENT", "## SUMMARY", "## ARTIFACTS", "## NEXT STEPS")
                    ):
                        continue

                # 修订稿真正开始输出 → 丢弃上一版草稿并通知前端清屏
                is_new_output = bool(tool_call_chunks) or (
                    isinstance(content, str) and bool(content.strip())
                )
                if pending_revision and is_new_output:
                    assistant_content = ""
                    tool_calls_buffer = []
                    pending_revision = False
                    yield sse_event("revision", revision_payload or {"verdict": "needs_revision"})
                    revision_payload = None

                # AIMessage with tool_call_chunks → tool_start / tool_args
                if tool_call_chunks:
                    # 首次收到工具调用时结束 thinking 状态
                    if not thinking_emitted:
                        yield sse_event("thinking", {"status": "end"})
                        thinking_emitted = True
                    for tc in tool_call_chunks:
                        if isinstance(tc, dict):
                            if tc.get("name"):
                                tool_calls_buffer.append({
                                    "id": tc.get("id", str(uuid.uuid4())),
                                    "name": tc["name"],
                                    "args": "",
                                    "status": "running",
                                })
                                yield sse_event("tool_start", {
                                    "name": tc["name"],
                                    "id": tc.get("id", ""),
                                })
                            if tc.get("args"):
                                # 追加到最近的 tool_call
                                if tool_calls_buffer:
                                    tool_calls_buffer[-1]["args"] += tc["args"]
                                yield sse_event("tool_args", {"args": tc["args"]})
                    continue

                # ToolMessage → tool_result / tool_end
                if token_type == "tool":
                    tool_name = getattr(token, "name", "unknown")
                    tool_content = content if isinstance(content, str) else str(content)
                    # 更新 buffer 中对应工具的状态
                    for tc in tool_calls_buffer:
                        if tc["name"] == tool_name and tc["status"] == "running":
                            tc["result"] = tool_content[:1000]
                            tc["status"] = "done"
                            break

                    # 检测 TODO 工具调用，发射任务列表更新事件
                    if "todo" in tool_name.lower() or "task" in tool_name.lower():
                        try:
                            # 尝试从工具参数中提取 todo 列表
                            todo_args = None
                            for tc in tool_calls_buffer:
                                if tc["name"] == tool_name and tc.get("args"):
                                    todo_args = tc["args"]
                                    break
                            if todo_args:
                                yield sse_event("todo_update", {
                                    "tool": tool_name,
                                    "args": todo_args[:2000],
                                    "result": tool_content[:500],
                                })
                        except Exception:
                            pass

                    record_tool_call(tool_name, "ok")
                    yield sse_event("tool_result", {
                        "name": tool_name,
                        "content": tool_content[:2000],
                    })
                    yield sse_event("tool_end", {
                        "id": getattr(token, "tool_call_id", ""),
                    })
                    continue

                # AIMessage 纯文本 → token 事件
                if content and isinstance(content, str) and content.strip():
                    # 首次收到 token 时结束 thinking
                    if not thinking_emitted:
                        yield sse_event("thinking", {"status": "end"})
                        thinking_emitted = True
                    assistant_content += content

                    # 判断来源：优先使用子Agent的 lc_agent_name 元数据
                    source = "main"
                    hint = f"{agent_name} {namespace or ''}".lower()
                    if "analyst" in hint or "procurement-analyst" in hint:
                        source = "analyst"
                    elif "order" in hint or "procurement-order" in hint:
                        source = "order"
                    yield sse_event("token", {"content": content, "source": source})

        # ===== 流正常结束 =====
        if assistant_content:
            display_messages.append({
                "id": str(uuid.uuid4()),
                "role": "assistant",
                "content": assistant_content,
                "toolCalls": tool_calls_buffer if tool_calls_buffer else None,
                "timestamp": datetime.now().isoformat(),
            })

        await agent_loader.save_display_messages(thread_id, display_messages, tenant_id=tenant_id, user_id=user_id)
        await agent_loader.save_harness_trace(thread_id, harness_trace, tenant_id=tenant_id)

        # 自动生成会话标题（首条消息前20字）
        if message:
            title = message[:20] + "..." if len(message) > 20 else message
            await agent_loader.save_conversation(thread_id, user_id, title, username, tenant_id=tenant_id)

        record_llm_usage(LLM_MODEL, usage_prompt, usage_completion)
        yield sse_event("done", {
            "thread_id": thread_id,
            "interrupted": False,
            "usage": {
                "prompt_tokens": usage_prompt,
                "completion_tokens": usage_completion,
            },
        })

    except Exception as e:
        web_logger.error(f"Stream error for thread {thread_id}: {e}", exc_info=True)

        # 出错时也尽量持久化已产生的消息，避免用户消息丢失
        try:
            if assistant_content:
                display_messages.append({
                    "id": str(uuid.uuid4()),
                    "role": "assistant",
                    "content": assistant_content,
                    "toolCalls": tool_calls_buffer if tool_calls_buffer else None,
                    "timestamp": datetime.now().isoformat(),
                })
            await agent_loader.save_display_messages(thread_id, display_messages, tenant_id=tenant_id, user_id=user_id)
            if message:
                title = message[:20] + "..." if len(message) > 20 else message
                await agent_loader.save_conversation(thread_id, user_id, title, username, tenant_id=tenant_id)
        except Exception as save_err:
            web_logger.warning(f"Failed to persist messages on error: {save_err}")

        record_llm_usage(LLM_MODEL, usage_prompt, usage_completion)
        yield sse_event("error", {"message": f"服务内部错误: {str(e)[:200]}"})
        yield sse_event("done", {
            "thread_id": thread_id,
            "interrupted": False,
            "usage": {
                "prompt_tokens": usage_prompt,
                "completion_tokens": usage_completion,
            },
        })
    finally:
        # 恢复上下文，避免沙箱在并发请求之间串用
        agent_loader.deactivate(sandbox_token)


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    identity: Identity = Depends(rate_limit_dependency),
):
    """SSE 流式对话端点（身份来自 JWT/dev header，不信任请求体 user_id）"""
    identity = apply_dev_identity(identity, request.user_id, request.username)
    thread_id = request.thread_id or agent_loader.generate_thread_id()

    # 在返回流之前完成 Agent 准备（失败直接 500，避免 SSE 长时间无响应）
    entry = await agent_loader.get_agent(
        identity.tenant_id, identity.user_id, identity.username
    )

    return StreamingResponse(
        stream_chat_response(
            message=request.message,
            thread_id=thread_id,
            user_id=identity.user_id,
            username=identity.username,
            tenant_id=identity.tenant_id,
            agent=entry["agent"],
            trace_id=current_trace_id(),
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Thread-Id": thread_id,
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{thread_id}/resume")
async def chat_resume(
    thread_id: str,
    request: ResumeRequest,
    identity: Identity = Depends(rate_limit_dependency),
):
    """中断恢复端点（按当前身份校验租户/用户归属）"""
    identity = apply_dev_identity(identity, request.user_id, request.username)
    record = await agent_loader.get_conversation(thread_id, identity.tenant_id) or {}
    if record and record.get("user_id") not in (None, identity.user_id):
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="无权恢复该会话")

    username = record.get("username") or identity.username

    # 审批/补充动作落审计
    await agent_loader.save_approval_audit(
        thread_id=thread_id,
        tenant_id=identity.tenant_id,
        user_id=identity.user_id,
        resume_data=request.resume,
        trace_id=current_trace_id(),
    )

    entry = await agent_loader.get_agent(
        identity.tenant_id, identity.user_id, username
    )

    return StreamingResponse(
        stream_chat_response(
            message="",
            thread_id=thread_id,
            user_id=identity.user_id,
            username=username,
            resume_data=request.resume,
            tenant_id=identity.tenant_id,
            agent=entry["agent"],
            trace_id=current_trace_id(),
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Thread-Id": thread_id,
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{thread_id}/state")
async def chat_state(thread_id: str, identity: Identity = Depends(get_identity)):
    """获取 Agent 状态（是否处于中断中）"""
    entry = await agent_loader.get_agent(identity.tenant_id, identity.user_id, identity.username)
    config = agent_loader.create_config(
        thread_id, identity.user_id, identity.username, identity.tenant_id
    )
    try:
        state = await entry["agent"].aget_state(config)
        is_interrupted = bool(state.next) if state else False
        return {"thread_id": thread_id, "interrupted": is_interrupted}
    except Exception:
        return {"thread_id": thread_id, "interrupted": False}


@router.get("/{thread_id}/history")
async def chat_history(thread_id: str, identity: Identity = Depends(get_identity)):
    """获取对话消息历史"""
    messages = await agent_loader.get_display_messages(thread_id, identity.tenant_id)
    return {"thread_id": thread_id, "messages": messages}