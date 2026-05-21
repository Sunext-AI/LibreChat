from collections.abc import Iterable

from qdrant_client import QdrantClient, models

from app.config import Settings
from app.models import DocumentInfo
from app.pipeline.chunker import Chunk
from app.store.collections import SHARED_COLLECTION, USER_COLLECTION, collection_for
from app.store.points import point_id, qdrant_score_to_distance


INDEXED_FIELDS = ("file_id", "user_id", "entity_id")


class QdrantStore:
    def __init__(self, settings: Settings, client: QdrantClient | None = None) -> None:
        self.settings = settings
        self.client = client or QdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key,
        )

    def bootstrap(self) -> None:
        for collection in (USER_COLLECTION, SHARED_COLLECTION):
            self._ensure_collection(collection)
            self._ensure_indexes(collection)

    def health(self) -> bool:
        self.client.get_collections()
        return True

    def upsert_chunks(
        self,
        *,
        file_id: str,
        user_id: str,
        entity_id: str | None,
        source: str,
        chunks: list[Chunk],
        vectors: list[list[float]],
    ) -> int:
        collection = collection_for(entity_id)
        points = [
            models.PointStruct(
                id=point_id(file_id, index),
                vector=vector,
                payload={
                    "file_id": file_id,
                    "user_id": user_id,
                    "entity_id": entity_id,
                    "source": source,
                    "page": chunk.page,
                    "chunk_index": index,
                    "text": chunk.text,
                },
            )
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
        ]
        if not points:
            return 0
        self.client.upsert(collection_name=collection, points=points, wait=True)
        return len(points)

    def search(
        self,
        *,
        file_id: str,
        user_id: str,
        entity_id: str | None,
        vector: list[float],
        limit: int,
    ) -> list[tuple[DocumentInfo, float]]:
        collection = collection_for(entity_id)
        results = self.client.search(
            collection_name=collection,
            query_vector=vector,
            query_filter=self._filter(file_id=file_id, user_id=user_id, entity_id=entity_id),
            limit=limit,
            with_payload=True,
        )
        return [self._result_to_document(result) for result in results]

    def full_context(self, *, file_id: str, user_id: str) -> str:
        points = self._scroll_all(
            collection_name=USER_COLLECTION,
            scroll_filter=self._filter(file_id=file_id, user_id=user_id, entity_id=None),
        )
        sorted_points = sorted(points, key=lambda point: int((point.payload or {}).get("chunk_index", 0)))
        return "\n\n".join(str((point.payload or {}).get("text", "")).strip() for point in sorted_points)

    def delete_documents(self, file_ids: Iterable[str]) -> int:
        ids = [file_id for file_id in file_ids if file_id]
        if not ids:
            return 0

        deleted = 0
        for collection in (USER_COLLECTION, SHARED_COLLECTION):
            scroll_filter = models.Filter(
                must=[
                    models.FieldCondition(
                        key="file_id",
                        match=models.MatchAny(any=ids),
                    )
                ]
            )
            deleted += self.client.count(
                collection_name=collection,
                count_filter=scroll_filter,
                exact=True,
            ).count
            self.client.delete(
                collection_name=collection,
                points_selector=models.FilterSelector(filter=scroll_filter),
                wait=True,
            )
        return deleted

    def _ensure_collection(self, collection: str) -> None:
        try:
            self.client.get_collection(collection)
            return
        except Exception:
            self.client.create_collection(
                collection_name=collection,
                vectors_config=models.VectorParams(
                    size=self.settings.embedding_dimensions,
                    distance=models.Distance.COSINE,
                    on_disk=False,
                ),
                hnsw_config=models.HnswConfigDiff(m=16, ef_construct=100),
                optimizers_config=models.OptimizersConfigDiff(default_segment_number=2),
            )
            return

    def _ensure_indexes(self, collection: str) -> None:
        for field_name in INDEXED_FIELDS:
            try:
                self.client.create_payload_index(
                    collection_name=collection,
                    field_name=field_name,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )
            except Exception:
                continue

    def _filter(self, *, file_id: str, user_id: str, entity_id: str | None) -> models.Filter:
        ownership = (
            models.FieldCondition(key="entity_id", match=models.MatchValue(value=entity_id))
            if entity_id
            else models.FieldCondition(key="user_id", match=models.MatchValue(value=user_id))
        )
        return models.Filter(
            must=[
                models.FieldCondition(key="file_id", match=models.MatchValue(value=file_id)),
                ownership,
            ]
        )

    def _scroll_all(
        self,
        *,
        collection_name: str,
        scroll_filter: models.Filter,
    ) -> list[models.Record]:
        points: list[models.Record] = []
        offset = None
        while True:
            page, offset = self.client.scroll(
                collection_name=collection_name,
                scroll_filter=scroll_filter,
                limit=1000,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            points.extend(page)
            if offset is None:
                return points

    def _result_to_document(self, result: models.ScoredPoint) -> tuple[DocumentInfo, float]:
        payload = result.payload or {}
        document = DocumentInfo(
            metadata={
                "source": payload.get("source"),
                "page": payload.get("page"),
                "ticker": payload.get("ticker"),
                "year": payload.get("year"),
                "report_name": payload.get("report_name"),
                "source_path": payload.get("source_path"),
            },
            page_content=str(payload.get("text", "")),
        )
        return document, qdrant_score_to_distance(result.score)
