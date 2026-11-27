from types import SimpleNamespace

from src.agent.schema import (
    UserPreferences,
    load_user_preferences,
    merge_user_preferences,
    save_user_preferences,
)


class FakeStore:
    def __init__(self):
        self.data = {}

    def get(self, namespace, key):
        value = self.data.get((tuple(namespace), key))
        return None if value is None else SimpleNamespace(value=value)

    def put(self, namespace, key, value):
        self.data[(tuple(namespace), key)] = value
        return SimpleNamespace(value=value)


def test_preferences_are_isolated_by_tenant_and_user():
    store = FakeStore()
    merge_user_preferences(store, "u1", {"preferred_chart_type": "pie"}, "tenant-a")
    merge_user_preferences(store, "u1", {"preferred_output": "table"}, "tenant-b")

    a = load_user_preferences(store, "u1", "tenant-a")
    b = load_user_preferences(store, "u1", "tenant-b")
    assert a.preferred_chart_type == "pie"
    assert a.preferred_output == "markdown"
    assert b.preferred_chart_type == "bar"
    assert b.preferred_output == "table"


def test_recent_lists_merge_and_dedupe():
    store = FakeStore()
    merge_user_preferences(store, "u1", {"recent_suppliers": ["博世"]}, "t")
    merge_user_preferences(store, "u1", {"recent_suppliers": ["电装", "博世"]}, "t")
    prefs = load_user_preferences(store, "u1", "t")
    assert prefs.recent_suppliers == ["博世", "电装"]


def test_legacy_namespace_read_for_default_tenant():
    store = FakeStore()
    # 只放旧版 namespace 数据：("user-preferences", user_id)
    store.data[(("user-preferences", "legacy-user"), "preferences")] = {
        "preferred_chart_type": "line"
    }
    prefs = load_user_preferences(store, "legacy-user", "default")
    assert prefs.preferred_chart_type == "line"


def test_from_dict_ignores_unknown_fields():
    prefs = UserPreferences.from_dict({"preferred_language": "en", "unknown": 1})
    assert prefs.preferred_language == "en"
    assert not hasattr(prefs, "unknown")
