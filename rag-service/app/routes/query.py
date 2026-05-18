from time import perf_counter

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import current_user_id
from app.config import Settings, get_settings
from app.dependencies import get_embedder, get_store
from app.metrics import rag_query_latency_seconds, rag_query_total
from app.models import QueryRequest
from app.pipeline.embedder import AzureEmbedder
from app.store.qdrant import QdrantStore


router = APIRouter()


@router.post("/query")
async def query(
    request: QueryRequest,
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings),
    embedder: AzureEmbedder = Depends(get_embedder),
    store: QdrantStore = Depends(get_store),
) -> list[list[object]]:
    if len(request.query) > settings.max_query_chars:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Query is too long")

    started = perf_counter()
    try:
        vector = await embedder.embed_query(request.query)
        results = store.search(
            file_id=request.file_id,
            user_id=user_id,
            entity_id=request.entity_id,
            vector=vector,
            limit=request.k,
        )
        rag_query_total.inc()
        return [[document.model_dump(), distance] for document, distance in results]
    finally:
        rag_query_latency_seconds.observe(perf_counter() - started)
