"""
AgentLoader：按 (tenant_id, user_id) 管理 Agent 实例与会话持久化。

生产改造点：
- 不再全局单例一个 Agent；每个租户+用户独立 Agent/沙箱，带 LRU 上限
- checkpoint thread_id 带租户+用户前缀，避免跨租户串状态
- Store / 偏好 / 技能 / 会话全部按租户隔离
- 删除会话时同步删除 checkpoint
- 审批动作写审计表 approval_audit
"""
from __future__ import annotations

import asyncio
import uuid
from collections import OrderedDict
from datetime import datetime
from typing import Optional

from ..agent.config import MAX_AGENTS_CACHE, SANDBOX_MODE, SANDBOX_SHARED
from ..agent.log_utils import web_logger
from ..agent.schema import ConversationRecord, DisplayMessage
from .web_config import get_db


def _tenant_filter(tenant_id: str, base: dict | None = None) -> dict:
    """默认租户兼容旧数据（旧文档没有 tenant_id 字段）。"""
    query = dict(base or {})
    if (tenant_id or "default") == "default":
        query["$or"] = [{"tenant_id": "default"}, {"tenant_id": {"$exists": False}}]
    else:
        query["tenant_id"] = tenant_id
    return query


class AgentLoader:
    """Agent 加载器（按 tenant:user 缓存，LRU 淘汰）。"""

    def __init__(self):
        self._initialized = False
        self._agents: "OrderedDict[str, dict]" = OrderedDict()
        self._key_locks: dict[str, asyncio.Lock] = {}
        self._lock = asyncio.Lock()
        self._checkpointer = None
        self._store = None
        self._mongo_client = None

    # ============================================================
    # 初始化 / Agent 获取
    # ============================================================

    async def initialize(self):
        """初始化持久化基础设施（MongoDB checkpointer/store + 索引 + 异步偏好 worker）。"""
        if self._initialized:
            return

        web_logger.info("Initializing persistence...")
        from langgraph.checkpoint.mongodb import MongoDBSaver
        from pymongo import MongoClient
        from .mongodb_store import MongoDBStore
        from .web_config import MONGODB_URI, MONGODB_DB_NAME

        self._mongo_client = MongoClient(MONGODB_URI)
        self._checkpointer = MongoDBSaver(self._mongo_client)
        self._store = MongoDBStore(
            uri=MONGODB_URI,
            db_name=MONGODB_DB_NAME,
            collection_name="langgraph_store",
        )

        await self._ensure_indexes()

        # 异步偏好抽取 worker（生产可替换为 Redis/MQ）
        try:
            from ..agent.memory.preference_worker import ensure_worker
            ensure_worker(self._store)
        except Exception as e:
            web_logger.warning(f"Preference worker not started: {e}")

        self._initialized = True
        web_logger.info("Persistence initialized")

    async def _ensure_indexes(self):
        try:
            db = get_db()
            await db.conversations.create_index(
                [("tenant_id", 1), ("user_id", 1), ("updated_at", -1)]
            )
            await db.conversations.create_index(
                [("tenant_id", 1), ("thread_id", 1)], unique=True
            )
            await db.display_messages.create_index(
                [("tenant_id", 1), ("thread_id", 1)], unique=True
            )
            await db.harness_traces.create_index(
                [("tenant_id", 1), ("thread_id", 1)], unique=True
            )
            await db.approval_audit.create_index(
                [("tenant_id", 1), ("user_id", 1), ("created_at", -1)]
            )
        except Exception as e:
            web_logger.warning(f"Failed to create indexes: {e}")

    async def get_agent(
        self,
        tenant_id: str = "default",
        user_id: str = "default_user",
        username: str = "用户",
    ) -> dict:
        """获取（或创建）指定租户+用户的 Agent 实例。"""
        await self.initialize()
        key = f"{tenant_id}:{user_id}"

        # 同一用户并发请求只创建一次 Agent；不同用户之间不互相阻塞
        key_lock = self._key_locks.setdefault(key, asyncio.Lock())
        async with key_lock:
            async with self._lock:
                entry = self._agents.get(key)
                if entry is not None:
                    self._agents.move_to_end(key)
                    return entry

            from ..agent.main_agent import create_main_agent, precompute_agent_context

            context = await precompute_agent_context(
                user_id=user_id,
                username=username,
                store=self._store,
                tenant_id=tenant_id,
            )
            # create_main_agent 内部有同步 Docker/MCP 调用，放到线程避免阻塞事件循环

            sandbox_out: dict = {}
            agent = await asyncio.to_thread(
                create_main_agent,
                context,
                self._checkpointer,
                self._store,
                sandbox_out,
            )
            entry = {
                "key": key,
                "tenant_id": tenant_id,
                "user_id": user_id,
                "agent": agent,
                "sandbox": sandbox_out.get("sandbox"),
                "created_at": datetime.now().isoformat(),
            }

            async with self._lock:
                self._agents[key] = entry
                self._agents.move_to_end(key)
                web_logger.info(f"Agent cached for {key} (cache={len(self._agents)})")
                while len(self._agents) > max(1, MAX_AGENTS_CACHE):
                    old_key, _old_entry = self._agents.popitem(last=False)
                    web_logger.info(f"Agent cache evicted: {old_key}")
            return entry
    @staticmethod
    def _release_sandbox(key: str) -> None:
        """仅 managed 模式销毁独立沙箱；共享容器不能销毁。"""
        if SANDBOX_MODE != "managed" or SANDBOX_SHARED:
            return
        try:
            from ..agent.backends.sandbox_manager import sandbox_manager
            sandbox_manager.destroy_user_sandbox(key)
            web_logger.info(f"Sandbox released for evicted agent: {key}")
        except Exception as e:
            web_logger.warning(f"Failed to release sandbox for {key}: {e}")

    def _get_cached(self, tenant_id: str, user_id: str) -> dict | None:
        return self._agents.get(f"{tenant_id}:{user_id}")

    def activate(self, tenant_id: str, user_id: str):
        """把当前请求绑定到该用户沙箱（ContextVar），返回 reset token。"""
        entry = self._get_cached(tenant_id, user_id)
        if not entry or entry.get("sandbox") is None:
            return None
        from ..agent.backends.sandbox_holder import set_sandbox
        return set_sandbox(entry["sandbox"])

    def bind_sandbox(self, tenant_id: str, user_id: str, sandbox):
        """main_agent 创建时把沙箱登记到对应缓存项。"""
        key = f"{tenant_id}:{user_id}"
        entry = self._agents.get(key)
        if entry is not None:
            entry["sandbox"] = sandbox

    @staticmethod
    def deactivate(token) -> None:
        if token is None:
            return
        from ..agent.backends.sandbox_holder import reset_sandbox
        reset_sandbox(token)

    # ============================================================
    # 运行配置 / 会话
    # ============================================================

    @staticmethod
    def checkpoint_thread_id(tenant_id: str, user_id: str, thread_id: str) -> str:
        return f"t:{tenant_id}:u:{user_id}:{thread_id}"

    def create_config(
        self,
        thread_id: str,
        user_id: str = "default_user",
        username: str = "用户",
        tenant_id: str = "default",
    ) -> dict:
        return {
            "configurable": {
                "thread_id": self.checkpoint_thread_id(tenant_id, user_id, thread_id),
                "client_thread_id": thread_id,
                "tenant_id": tenant_id,
                "user_id": user_id,
                "username": username,
            }
        }

    def generate_thread_id(self) -> str:
        return str(uuid.uuid4())

    async def save_display_messages(
        self,
        thread_id: str,
        messages: list,
        tenant_id: str = "default",
        user_id: str = "default_user",
    ):
        normalized = []
        for msg in messages:
            if isinstance(msg, dict):
                try:
                    normalized.append(DisplayMessage(**msg).model_dump(exclude_none=True))
                except Exception:
                    normalized.append(msg)
            else:
                normalized.append(msg)

        db = get_db()
        await db.display_messages.update_one(
            {"tenant_id": tenant_id, "thread_id": thread_id},
            {
                "$set": {
                    "tenant_id": tenant_id,
                    "thread_id": thread_id,
                    "user_id": user_id,
                    "messages": normalized,
                    "updated_at": datetime.now().isoformat(),
                }
            },
            upsert=True,
        )

    async def get_display_messages(
        self, thread_id: str, tenant_id: str = "default"
    ) -> list:
        db = get_db()
        doc = await db.display_messages.find_one(
            _tenant_filter(tenant_id, {"thread_id": thread_id})
        )
        return doc.get("messages", []) if doc else []

    async def save_conversation(
        self,
        thread_id: str,
        user_id: str,
        title: str = "新对话",
        username: str = "用户",
        tenant_id: str = "default",
    ):
        record = ConversationRecord(
            tenant_id=tenant_id,
            thread_id=thread_id,
            user_id=user_id,
            username=username,
            title=title,
        )
        db = get_db()
        await db.conversations.update_one(
            {"tenant_id": tenant_id, "thread_id": record.thread_id},
            {
                "$set": {
                    "tenant_id": tenant_id,
                    "user_id": record.user_id,
                    "username": record.username,
                    "title": record.title,
                    "updated_at": datetime.now().isoformat(),
                },
                "$setOnInsert": {"created_at": record.created_at},
            },
            upsert=True,
        )

    async def get_conversation(
        self, thread_id: str, tenant_id: str = "default"
    ) -> dict | None:
        db = get_db()
        doc = await db.conversations.find_one(
            _tenant_filter(tenant_id, {"thread_id": thread_id})
        )
        if doc and "_id" in doc:
            doc["_id"] = str(doc["_id"])
        return doc

    async def get_conversations(
        self, user_id: str, tenant_id: str = "default"
    ) -> list:
        db = get_db()
        cursor = db.conversations.find(
            _tenant_filter(tenant_id, {"user_id": user_id})
        ).sort("updated_at", -1)
        conversations = []
        async for doc in cursor:
            doc["_id"] = str(doc["_id"])
            conversations.append(doc)
        return conversations

    async def delete_conversation(
        self, thread_id: str, tenant_id: str = "default", user_id: str = "default_user"
    ):
        db = get_db()
        await db.conversations.delete_many(_tenant_filter(tenant_id, {"thread_id": thread_id}))
        await db.display_messages.delete_many(_tenant_filter(tenant_id, {"thread_id": thread_id}))
        await db.harness_traces.delete_many(_tenant_filter(tenant_id, {"thread_id": thread_id}))

        if self._checkpointer is not None:
            try:
                checkpoint_id = self.checkpoint_thread_id(tenant_id, user_id, thread_id)
                await self._checkpointer.adelete_thread(checkpoint_id)
            except Exception as e:
                web_logger.warning(f"Failed to delete checkpoints for {thread_id}: {e}")

    async def save_harness_trace(
        self, thread_id: str, trace: list, tenant_id: str = "default"
    ):
        db = get_db()
        await db.harness_traces.update_one(
            {"tenant_id": tenant_id, "thread_id": thread_id},
            {
                "$set": {
                    "tenant_id": tenant_id,
                    "thread_id": thread_id,
                    "trace": trace,
                    "updated_at": datetime.now().isoformat(),
                }
            },
            upsert=True,
        )

    async def save_approval_audit(
        self,
        thread_id: str,
        tenant_id: str,
        user_id: str,
        resume_data: dict,
        trace_id: str = "",
    ):
        """记录人工审批/补充信息动作，便于审计。"""
        try:
            db = get_db()
            await db.approval_audit.insert_one(
                {
                    "tenant_id": tenant_id,
                    "user_id": user_id,
                    "thread_id": thread_id,
                    "trace_id": trace_id,
                    "resume_data": resume_data,
                    "created_at": datetime.now().isoformat(),
                }
            )
        except Exception as e:
            web_logger.warning(f"Failed to write approval audit: {e}")

    async def close(self):
        """关闭资源（managed 模式销毁独立沙箱，共享容器保留）。"""
        for key in list(self._agents.keys()):
            self._release_sandbox(key)
        self._agents.clear()
        try:
            if self._store is not None:
                self._store.close()
        except Exception:
            pass
        try:
            if self._mongo_client is not None:
                self._mongo_client.close()
        except Exception:
            pass


# 全局单例
agent_loader = AgentLoader()
