import pytest
from pydantic import ValidationError

from app.models import QueryRequest


def test_query_request_clamps_k() -> None:
    assert QueryRequest(file_id="file-1", query="hello", k=100).k == 50
    assert QueryRequest(file_id="file-1", query="hello", k=0).k == 1


def test_query_request_rejects_bad_file_id() -> None:
    with pytest.raises(ValidationError):
        QueryRequest(file_id="../bad", query="hello")

