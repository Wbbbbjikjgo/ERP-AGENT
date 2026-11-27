"""
历史会话管理（按租户 + 用户隔离）
会话列表 / 消息查询 / 会话删除
"""
from fastapi import APIRouter, Depends, HTTPException

from ..agent_loader import agent_loader
from ..security import Identity, get_identity

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("")
async def list_conversations(identity: Identity = Depends(get_identity)):
    """获取当前身份的会话列表"""
    conversations = await agent_loader.get_conversations(
        identity.user_id, identity.tenant_id
    )
    return {"conversations": conversations}


@router.get("/{thread_id}/messages")
async def get_messages(thread_id: str, identity: Identity = Depends(get_identity)):
    """获取指定会话的消息列表（校验租户/用户归属）"""
    record = await agent_loader.get_conversation(thread_id, identity.tenant_id)
    if record and record.get("user_id") not in (None, identity.user_id):
        raise HTTPException(status_code=403, detail="无权访问该会话")
    messages = await agent_loader.get_display_messages(thread_id, identity.tenant_id)
    return {"thread_id": thread_id, "messages": messages}


@router.delete("/{thread_id}")
async def delete_conversation(thread_id: str, identity: Identity = Depends(get_identity)):
    """删除会话（含 checkpoint）"""
    record = await agent_loader.get_conversation(thread_id, identity.tenant_id)
    if record and record.get("user_id") not in (None, identity.user_id):
        raise HTTPException(status_code=403, detail="无权删除该会话")
    await agent_loader.delete_conversation(
        thread_id, identity.tenant_id, identity.user_id
    )
    return {"success": True, "message": f"会话 {thread_id} 已删除"}
