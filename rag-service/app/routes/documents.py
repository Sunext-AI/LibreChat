from fastapi import APIRouter, Depends

from app.auth import current_user_id
from app.dependencies import get_store
from app.models import DeleteResponse
from app.store.qdrant import QdrantStore


router = APIRouter()


@router.delete("/documents", response_model=DeleteResponse)
def delete_documents(
    file_ids: list[str],
    user_id: str = Depends(current_user_id),
    store: QdrantStore = Depends(get_store),
) -> DeleteResponse:
    del user_id
    deleted = store.delete_documents(file_ids)
    return DeleteResponse(deleted=deleted)


@router.get("/documents/{file_id}/context")
def full_context(
    file_id: str,
    user_id: str = Depends(current_user_id),
    store: QdrantStore = Depends(get_store),
) -> str:
    return store.full_context(file_id=file_id, user_id=user_id)

