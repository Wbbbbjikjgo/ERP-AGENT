import pytest
from pydantic import ValidationError

from src.agent.schema import (
    ConversationRecord,
    DisplayMessage,
    ResumeRequest,
    UserPreferences,
    preferences_to_prompt,
)


def test_resume_request_accepts_both_field_names():
    assert ResumeRequest(resume={"a": 1}).resume == {"a": 1}
    assert ResumeRequest(resume_data={"b": 2}).resume == {"b": 2}
    with pytest.raises(ValidationError):
        ResumeRequest()


def test_display_message_normalization():
    msg = DisplayMessage(role="assistant", content="hi", toolCalls=[{"id": "1"}])
    dumped = msg.model_dump(exclude_none=True)
    assert dumped["role"] == "assistant"
    assert dumped["toolCalls"] == [{"id": "1"}]


def test_conversation_record_has_tenant():
    record = ConversationRecord(tenant_id="t1", thread_id="th", user_id="u1")
    assert record.tenant_id == "t1"


def test_preferences_prompt_contains_values():
    text = preferences_to_prompt(UserPreferences(preferred_chart_type="pie"))
    assert "pie" in text
