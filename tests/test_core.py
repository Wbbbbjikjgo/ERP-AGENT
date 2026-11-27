from src.agent.observability import (
    bind_identity,
    current_trace_id,
    current_tenant_id,
    current_user_id,
    trace_headers,
)
from src.agent.schema import DisplayMessage, ResumeRequest
from src.api_view.agent_loader import AgentLoader


def test_trace_context():
    bind_identity("tenantA", "alice", "trace-123")
    assert current_tenant_id() == "tenantA"
    assert current_user_id() == "alice"
    assert current_trace_id() == "trace-123"
    headers = trace_headers()
    assert headers["X-Request-Id"] == "trace-123"
    assert headers["X-Tenant-Id"] == "tenantA"


def test_resume_request_compat():
    assert ResumeRequest(resume={"a": 1}).resume == {"a": 1}
    assert ResumeRequest(resume_data={"b": 2}).resume == {"b": 2}


def test_display_message_normalization():
    msg = DisplayMessage(role="assistant", content="hi", toolCalls=[{"id": "1"}], extra="x")
    dumped = msg.model_dump(exclude_none=True)
    assert dumped["role"] == "assistant"
    assert dumped["toolCalls"] == [{"id": "1"}]
    assert dumped["extra"] == "x"


def test_agent_loader_thread_namespacing():
    loader = AgentLoader()
    assert loader.checkpoint_thread_id("t1", "u1", "abc") == "t:t1:u:u1:abc"
    cfg = loader.create_config("abc", "u1", "Alice", "t1")
    assert cfg["configurable"]["thread_id"] == "t:t1:u:u1:abc"
    assert cfg["configurable"]["client_thread_id"] == "abc"
    assert cfg["configurable"]["tenant_id"] == "t1"
