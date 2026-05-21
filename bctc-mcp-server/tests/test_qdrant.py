from types import SimpleNamespace

from bctc_mcp_server.config import Settings
from bctc_mcp_server.qdrant import BctcQdrantStore


class QueryOnlyClient:
    def __init__(self) -> None:
        self.calls = []

    def query_points(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(points=["point"])


def test_search_points_uses_query_points_for_new_qdrant_client() -> None:
    store = BctcQdrantStore(Settings())
    client = QueryOnlyClient()
    store.client = client

    points = store._search_points(vector=[0.1, 0.2], limit=3, query_filter=store._filter(ticker="FPT", year=2024))

    assert points == ["point"]
    assert client.calls[0]["collection_name"] == "librechat_shared_kb"
    assert client.calls[0]["query"] == [0.1, 0.2]
    assert client.calls[0]["limit"] == 3
    assert client.calls[0]["with_payload"] is True
