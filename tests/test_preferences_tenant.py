from types import SimpleNamespace

from src.agent.schema import (
    load_user_preferences,
    merge_user_preferences,
    UserPreferences,
)


class FakeStore:
    def __init__(self):
        self.data = {}

    def get(self, namespace, key):
        value = self.data.get((tuple(namespace), key))
        return None if value is None else SimpleNamespace(value=value)

    def put(self, namespace, key, value):
        self.data[(tuple(namespace), key)] = value
        return SimpleNamespace(namespace=tuple(namespace), key=key, value=value)


def test_preferences_isolated_by_tenant_and_user():
    store = FakeStore()
    merge_user_preferences(store, "u1", {"preferred_chart_type": "pie"}, tenant_id="t1")
    merge_user_preferences(store, "u1", {"preferred_chart_type": "line"}, tenant_id="t2")
    merge_user_preferences(store, "u2", {"preferred_chart_type": "bar"}, tenant_id="t1")

    assert load_user_preferences(store, "u1", "t1").preferred_chart_type == "pie"
    assert load_user_preferences(store, "u1", "t2").preferred_chart_type == "line"
    assert load_user_preferences(store, "u2", "t1").preferred_chart_type == "bar"


def test_preferences_incremental_merge():
    store = FakeStore()
    merge_user_preferences(store, "u1", {"recent_suppliers": ["博世"]}, tenant_id="t1")
    merge_user_preferences(
        store,
        "u1",
        {"recent_suppliers": ["电装"], "preferred_output": "table"},
        tenant_id="t1",
    )
    prefs = load_user_preferences(store, "u1", "t1")
    assert prefs.recent_suppliers == ["博世", "电装"]
    assert prefs.preferred_output == "table"
    assert prefs.preferred_chart_type == UserPreferences().preferred_chart_type
