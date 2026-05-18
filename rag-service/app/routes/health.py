from fastapi import APIRouter, Depends, HTTPException, status

from app.dependencies import get_store
from app.store.qdrant import QdrantStore


router = APIRouter()


@router.get("/health")
def health(store: QdrantStore = Depends(get_store)) -> dict[str, str]:
    try:
        store.health()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Qdrant is not reachable",
        ) from exc
    return {"status": "ok", "qdrant": "connected", "embedder": "azure-openai"}

