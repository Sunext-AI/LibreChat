SHARED_COLLECTION = "librechat_shared_kb"
USER_COLLECTION = "librechat_user_uploads"


def collection_for(entity_id: str | None) -> str:
    return SHARED_COLLECTION if entity_id else USER_COLLECTION

