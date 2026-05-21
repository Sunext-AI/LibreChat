from qdrant_client import QdrantClient, models

from bctc_mcp_server.config import Settings
from bctc_mcp_server.models import Citation, SearchHit


class BctcQdrantStore:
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
        ticker: str | None = None,
        year: int | None = None,
        report_type: str | None = None,
    ) -> list[SearchHit]:
        results = self._search_points(
            vector=vector,
            limit=limit,
            query_filter=self._filter(ticker=ticker, year=year),
        )
        hits = [self._to_hit(result) for result in results]
        if report_type:
            needle = report_type.casefold()
            hits = [
                hit
                for hit in hits
                if needle in (hit.report_name or "").casefold()
                or needle in (hit.source_path or "").casefold()
                or needle in hit.text.casefold()
            ]
        return hits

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

    def _filter(self, *, ticker: str | None, year: int | None) -> models.Filter:
        must: list[models.FieldCondition] = []
        if self.settings.entity_id:
            must.append(models.FieldCondition(key="entity_id", match=models.MatchValue(value=self.settings.entity_id)))
        if ticker:
            must.append(models.FieldCondition(key="ticker", match=models.MatchValue(value=ticker.upper())))
        if year:
            must.append(models.FieldCondition(key="year", match=models.MatchValue(value=year)))
        return models.Filter(must=must)

    def _to_hit(self, result: models.ScoredPoint) -> SearchHit:
        payload = result.payload or {}
        citation = Citation(
            ticker=self._str(payload.get("ticker")),
            year=self._int(payload.get("year")),
            report_name=self._str(payload.get("report_name")),
            source_path=self._str(payload.get("source_path")),
            chunk_index=self._int(payload.get("chunk_index")),
        )
        return SearchHit(
            text=str(payload.get("text", "")),
            score=float(result.score),
            ticker=citation.ticker,
            year=citation.year,
            report_name=citation.report_name,
            source_path=citation.source_path,
            chunk_index=citation.chunk_index,
            citation=citation,
        )

    def _str(self, value: object) -> str | None:
        return value if isinstance(value, str) else None

    def _int(self, value: object) -> int | None:
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
        return None
