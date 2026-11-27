import asyncio
import json

from src.mcp_server import idempotency


class FakeIdempotencyStore:
    def __init__(self):
        self.data = {}

    def begin(self, key):
        if key in self.data:
            status, result = self.data[key]
            if status == "completed":
                return "completed", result
            if status == "in_progress":
                return "in_progress", None
        self.data[key] = ("in_progress", None)
        return "new", None

    def finish(self, key, result):
        self.data[key] = ("completed", result)

    def fail(self, key, error):
        self.data[key] = ("failed", error)


def test_idempotent_executes_once(monkeypatch):
    fake = FakeIdempotencyStore()
    monkeypatch.setattr(idempotency, "idempotency_store", fake)

    calls = {"n": 0}

    async def fn():
        calls["n"] += 1
        return {"code": 200, "data": {"id": 1}}

    payload = {"orderNumber": "PO1", "orderDetail": [{"partId": 1, "quantity": 1, "unitPrice": 1}]}

    r1 = asyncio.run(idempotency.arun_idempotent("order_create", payload, fn))
    r2 = asyncio.run(idempotency.arun_idempotent("order_create", payload, fn))

    assert calls["n"] == 1
    assert r1 == r2
    assert r1["code"] == 200


def test_idempotent_in_progress_returns_409(monkeypatch):
    fake = FakeIdempotencyStore()
    monkeypatch.setattr(idempotency, "idempotency_store", fake)

    key = idempotency.compute_key("order_create", {"a": 1})
    fake.data[key] = ("in_progress", None)

    async def fn():
        return {"code": 200}

    result = asyncio.run(idempotency.arun_idempotent("order_create", {"a": 1}, fn))
    assert json.loads(result)["code"] == 409
