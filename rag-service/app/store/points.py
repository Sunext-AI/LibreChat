from uuid import NAMESPACE_URL, uuid5


def point_id(file_id: str, chunk_index: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"librechat-rag:{file_id}:{chunk_index}"))


def qdrant_score_to_distance(score: float | None) -> float:
    if score is None:
        return 1.0
    return max(0.0, 1.0 - score)

