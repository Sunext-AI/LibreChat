from types import SimpleNamespace

from policy_mcp_server.config import Settings
from policy_mcp_server.qdrant import PolicyQdrantStore


class QueryOnlyClient:
    def __init__(self) -> None:
        self.calls = []

    def query_points(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(points=["point"])


def test_search_points_uses_query_points_for_new_qdrant_client() -> None:
    store = PolicyQdrantStore(Settings())
    client = QueryOnlyClient()
    store.client = client

    points = store._search_points(vector=[0.1, 0.2], limit=3, query_filter=store._filter(department="14. IT"))

    assert points == ["point"]
    assert client.calls[0]["collection_name"] == "librechat_shared_kb"
    assert client.calls[0]["query"] == [0.1, 0.2]
    assert client.calls[0]["limit"] == 3
    assert client.calls[0]["with_payload"] is True


def test_filter_includes_entity_and_optional_metadata() -> None:
    store = PolicyQdrantStore(Settings())

    query_filter = store._filter(department="14. IT", document_type="policy", source_type=".doc")
    values = {condition.key: condition.match.value for condition in query_filter.must}

    assert values == {
        "entity_id": "company-policy",
        "department": "14. IT",
        "document_type": "policy",
        "source_type": ".doc",
    }
