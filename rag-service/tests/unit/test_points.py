from app.store.points import point_id, qdrant_score_to_distance


def test_point_id_is_deterministic() -> None:
    first = point_id("file-1", 3)
    second = point_id("file-1", 3)

    assert first == second
    assert first != point_id("file-1", 4)


def test_qdrant_score_to_distance() -> None:
    assert qdrant_score_to_distance(0.91) == 0.08999999999999997
    assert qdrant_score_to_distance(1.2) == 0.0
    assert qdrant_score_to_distance(None) == 1.0

