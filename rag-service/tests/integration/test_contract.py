from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import current_user_id
from app.config import get_settings
from app.dependencies import get_embedder, get_jobs, get_parser, get_processor, get_store
from app.models import DocumentInfo, JobStats
from app.pipeline.parser import DocumentParser
from app.routes import documents, embed, health, jobs, query, text


class FakeStore:
    def __init__(self) -> None:
        self.deleted_ids: list[str] = []

    def health(self) -> bool:
        return True

    def search(self, **kwargs):
        del kwargs
        return [
            (
                DocumentInfo(metadata={"source": "sample.txt", "page": None}, page_content="hello world"),
                0.12,
            )
        ]

    def delete_documents(self, file_ids):
        self.deleted_ids.extend(file_ids)
        return len(file_ids)

    def full_context(self, *, file_id: str, user_id: str) -> str:
        return f"{user_id}:{file_id}:context"


class FakeEmbedder:
    async def embed_query(self, text: str):
        del text
        return [0.1, 0.2, 0.3]


class FakeJobs:
    async def create(self, **kwargs):
        now = datetime.now(UTC)
        return {
            "_id": kwargs["file_id"],
            "file_id": kwargs["file_id"],
            "user_id": kwargs["user_id"],
            "entity_id": kwargs["entity_id"],
            "source_filename": kwargs["source_filename"],
            "temp_path": kwargs["temp_path"],
            "status": "pending",
            "attempts": 0,
            "error": None,
            "created_at": now,
            "updated_at": now,
        }

    async def get(self, file_id: str):
        now = datetime.now(UTC)
        return {
            "_id": file_id,
            "file_id": file_id,
            "user_id": "user-1",
            "entity_id": None,
            "source_filename": "sample.txt",
            "temp_path": None,
            "status": "done",
            "attempts": 1,
            "error": None,
            "created_at": now,
            "updated_at": now,
        }

    async def stats(self):
        return JobStats(done=1)


class FakeProcessor:
    async def process(self, file_id: str) -> None:
        del file_id


def create_test_app(tmp_path: Path) -> FastAPI:
    app = FastAPI()
    app.include_router(health.router)
    app.include_router(embed.router)
    app.include_router(query.router)
    app.include_router(documents.router)
    app.include_router(text.router)
    app.include_router(jobs.router)
    app.dependency_overrides[current_user_id] = lambda: "user-1"
    app.dependency_overrides[get_store] = FakeStore
    app.dependency_overrides[get_embedder] = FakeEmbedder
    app.dependency_overrides[get_jobs] = FakeJobs
    app.dependency_overrides[get_parser] = DocumentParser
    app.dependency_overrides[get_processor] = FakeProcessor
    app.dependency_overrides[get_settings] = lambda: SimpleNamespace(
        max_file_size=1024 * 1024,
        max_query_chars=4000,
        temp_dir=tmp_path,
    )
    return app


def test_query_contract(tmp_path: Path) -> None:
    client = TestClient(create_test_app(tmp_path))

    response = client.post("/query", json={"file_id": "file-1", "query": "hello", "k": 5})

    assert response.status_code == 200
    assert response.json() == [
        [{"metadata": {"source": "sample.txt", "page": None}, "page_content": "hello world"}, 0.12]
    ]


def test_delete_documents_accepts_array_body(tmp_path: Path) -> None:
    client = TestClient(create_test_app(tmp_path))

    response = client.request("DELETE", "/documents", json=["file-1", "file-2"])

    assert response.status_code == 200
    assert response.json() == {"deleted": 2}


def test_full_context_contract(tmp_path: Path) -> None:
    client = TestClient(create_test_app(tmp_path))

    response = client.get("/documents/file-1/context")

    assert response.status_code == 200
    assert response.json() == "user-1:file-1:context"
