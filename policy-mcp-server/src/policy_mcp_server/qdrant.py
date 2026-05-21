from qdrant_client import QdrantClient, models

from policy_mcp_server.config import Settings
from policy_mcp_server.models import Citation, DocumentChunk, DocumentResponse, PolicyFilters, SearchHit


class PolicyQdrantStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)

    def health(self) -> bool:
        self.client.get_collections()
        return True

    def search(
        self,
        *,
        vector: list[float],
        limit: int,
        department: str | None = None,
        document_type: str | None = None,
        source_type: str | None = None,
    ) -> list[SearchHit]:
        results = self._search_points(
            vector=vector,
            limit=limit,
            query_filter=self._filter(
                department=department,
                document_type=document_type,
                source_type=source_type,
            ),
        )
        return [self._to_hit(result) for result in results]

    def list_filters(self) -> PolicyFilters:
        points = self._scroll_points(query_filter=self._filter(), limit=10000)
        departments: set[str] = set()
        document_types: set[str] = set()
        source_types: set[str] = set()
        statuses: dict[str, int] = {}
        for point in points:
            payload = point.payload or {}
            self._add_str(departments, payload.get("department"))
            self._add_str(document_types, payload.get("document_type"))
            self._add_str(source_types, payload.get("source_type"))
            status = self._str(payload.get("status")) or "unknown"
            statuses[status] = statuses.get(status, 0) + 1
        return PolicyFilters(
            departments=sorted(departments),
            document_types=sorted(document_types),
            source_types=sorted(source_types),
            statuses=dict(sorted(statuses.items())),
        )

    def get_document(self, source_path: str) -> DocumentResponse | None:
        query_filter = models.Filter(
            must=[
                models.FieldCondition(key="entity_id", match=models.MatchValue(value=self.settings.entity_id)),
                models.FieldCondition(key="source_path", match=models.MatchValue(value=source_path)),
            ]
        )
        points = self._scroll_points(query_filter=query_filter, limit=1000)
        if not points:
            return None
        hits = [self._to_hit(point) for point in points]
        hits.sort(key=lambda hit: hit.chunk_index if hit.chunk_index is not None else -1)
        first = hits[0]
        return DocumentResponse(
            source_path=source_path,
            title=first.title,
            department=first.department,
            document_type=first.document_type,
            source_type=first.source_type,
            status=first.status,
            version=first.version,
            effective_date=first.effective_date,
            chunks=[
                DocumentChunk(chunk_index=hit.chunk_index or 0, text=hit.text, score=hit.score)
                for hit in hits
            ],
        )

    def _search_points(
        self,
        *,
        vector: list[float],
        limit: int,
        query_filter: models.Filter,
    ) -> list[models.ScoredPoint]:
        if hasattr(self.client, "search"):
            return self.client.search(
                collection_name=self.settings.collection,
                query_vector=vector,
                query_filter=query_filter,
                limit=limit,
                with_payload=True,
            )

        response = self.client.query_points(
            collection_name=self.settings.collection,
            query=vector,
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )
        return list(response.points)

    def _scroll_points(self, *, query_filter: models.Filter, limit: int) -> list[models.Record]:
        response = self.client.scroll(
            collection_name=self.settings.collection,
            scroll_filter=query_filter,
            limit=limit,
            with_payload=True,
            with_vectors=False,
        )
        points = response[0] if isinstance(response, tuple) else response.points
        return list(points)

    def _filter(
        self,
        *,
        department: str | None = None,
        document_type: str | None = None,
        source_type: str | None = None,
    ) -> models.Filter:
        must: list[models.FieldCondition] = [
            models.FieldCondition(key="entity_id", match=models.MatchValue(value=self.settings.entity_id))
        ]
        for key, value in {
            "department": department,
            "document_type": document_type,
            "source_type": source_type,
        }.items():
            if value:
                must.append(models.FieldCondition(key=key, match=models.MatchValue(value=value)))
        return models.Filter(must=must)

    def _to_hit(self, result: models.ScoredPoint | models.Record) -> SearchHit:
        payload = result.payload or {}
        citation = Citation(
            title=self._str(payload.get("title")),
            source_path=self._str(payload.get("source_path")),
            department=self._str(payload.get("department")),
            document_type=self._str(payload.get("document_type")),
            version=self._str(payload.get("version")),
            effective_date=self._str(payload.get("effective_date")),
            chunk_index=self._int(payload.get("chunk_index")),
        )
        score = getattr(result, "score", None)
        return SearchHit(
            text=str(payload.get("text", "")),
            score=float(score) if score is not None else 0,
            title=citation.title,
            department=citation.department,
            document_type=citation.document_type,
            source_type=self._str(payload.get("source_type")),
            status=self._str(payload.get("status")),
            version=citation.version,
            effective_date=citation.effective_date,
            source_path=citation.source_path,
            chunk_index=citation.chunk_index,
            citation=citation,
        )

    def _add_str(self, values: set[str], value: object) -> None:
        string_value = self._str(value)
        if string_value:
            values.add(string_value)

    def _str(self, value: object) -> str | None:
        return value if isinstance(value, str) else None

    def _int(self, value: object) -> int | None:
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
        return None
