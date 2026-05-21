from policy_mcp_server.config import Settings, get_settings
from policy_mcp_server.embeddings import EmbeddingClient
from policy_mcp_server.models import SearchResponse
from policy_mcp_server.qdrant import PolicyQdrantStore


class PolicyTools:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._embedder: EmbeddingClient | None = None
        self._store: PolicyQdrantStore | None = None

    @property
    def embedder(self) -> EmbeddingClient:
        if self._embedder is None:
            self._embedder = EmbeddingClient(self.settings)
        return self._embedder

    @property
    def store(self) -> PolicyQdrantStore:
        if self._store is None:
            self._store = PolicyQdrantStore(self.settings)
        return self._store

    def search_policy(
        self,
        query: str,
        department: str | None = None,
        document_type: str | None = None,
        source_type: str | None = None,
        top_k: int | None = None,
    ) -> dict[str, object]:
        limit = self._limit(top_k)
        enriched_query = " ".join(
            item for item in (department, document_type, source_type, query) if item
        )
        vector = self.embedder.embed_query(enriched_query)
        results = self.store.search(
            vector=vector,
            limit=limit,
            department=department,
            document_type=document_type,
            source_type=source_type,
        )
        return SearchResponse(
            query=query,
            filters={
                "department": department,
                "document_type": document_type,
                "source_type": source_type,
                "top_k": limit,
            },
            results=results,
        ).model_dump()

    def list_policy_filters(self) -> dict[str, object]:
        return self.store.list_filters().model_dump()

    def get_policy_document(self, source_path: str) -> dict[str, object]:
        document = self.store.get_document(source_path)
        if document is None:
            return {"source_path": source_path, "found": False, "chunks": []}
        payload = document.model_dump()
        payload["found"] = True
        return payload

    def _limit(self, top_k: int | None) -> int:
        if top_k is None:
            return self.settings.default_top_k
        return max(1, min(top_k, self.settings.max_top_k))
