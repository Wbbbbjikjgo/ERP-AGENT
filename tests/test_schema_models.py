from src.agent.schema import DisplayMessage, ResumeRequest


def test_resume_request_accepts_both_field_names():
    assert ResumeRequest(resume={"a": 1}).resume == {"a": 1}
    assert ResumeRequest(resume_data={"b": 2}).resume == {"b": 2}


def test_display_message_keeps_extra_fields():
    msg = DisplayMessage(role="assistant", content="hi", extra_field=1)
    dumped = msg.model_dump(exclude_none=True)
    assert dumped["role"] == "assistant"
    assert dumped["extra_field"] == 1
