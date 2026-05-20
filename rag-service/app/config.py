from functools import lru_cache
import os
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ENV_FILE_OPTION = "RAG_ENV_FILE"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    jwt_secret: str = Field(default="", alias="JWT_SECRET")
    qdrant_url: str = Field(default="http://qdrant:6333", alias="QDRANT_URL")
    qdrant_api_key: str | None = Field(default=None, alias="QDRANT_API_KEY")
    mongo_uri: str = Field(default="mongodb://mongodb:27017/LibreChat", alias="MONGO_URI")
    mongo_database: str = Field(default="LibreChat", alias="MONGO_DATABASE")
    rag_openai_api_key: str | None = Field(default=None, alias="RAG_OPENAI_API_KEY")
    azure_openai_api_key: str | None = Field(default=None, alias="AZURE_OPENAI_API_KEY")
    azure_openai_endpoint: str | None = Field(default=None, alias="AZURE_OPENAI_ENDPOINT")
    rag_openai_baseurl: str | None = Field(default=None, alias="RAG_OPENAI_BASEURL")
    openai_api_version: str = Field(default="2024-02-01", alias="OPENAI_API_VERSION")
    embeddings_model: str = Field(default="text-embedding-3-small", alias="EMBEDDINGS_MODEL")
    embedding_dimensions: int = Field(default=1536, alias="EMBEDDING_DIMENSIONS")
    max_file_size: int = Field(default=52_428_800, alias="MAX_FILE_SIZE")
    max_query_chars: int = Field(default=4000, alias="MAX_QUERY_CHARS")
    temp_dir: Path = Field(default=Path("/tmp/librechat-rag"), alias="RAG_TEMP_DIR")
    embedding_batch_size: int = Field(default=64, alias="EMBEDDING_BATCH_SIZE")
    embedding_concurrency: int = Field(default=4, alias="EMBEDDING_CONCURRENCY")
    job_attempt_limit: int = Field(default=3, alias="RAG_JOB_ATTEMPT_LIMIT")
    docling_warmup: bool = Field(default=True, alias="DOCLING_WARMUP")

    @property
    def embedding_api_key(self) -> str:
        api_key = self.rag_openai_api_key or self.azure_openai_api_key
        if not api_key:
            raise ValueError("RAG_OPENAI_API_KEY or AZURE_OPENAI_API_KEY is required")
        return api_key

    @property
    def embedding_endpoint(self) -> str:
        endpoint = self.azure_openai_endpoint or self.rag_openai_baseurl
        if not endpoint:
            raise ValueError("AZURE_OPENAI_ENDPOINT or RAG_OPENAI_BASEURL is required")
        return endpoint


@lru_cache
def get_settings() -> Settings:
    return Settings(_env_file=env_file_paths())


def env_file_paths() -> tuple[Path, ...]:
    explicit = os.getenv(ENV_FILE_OPTION)
    if explicit:
        return tuple(Path(path).expanduser() for path in explicit.split(os.pathsep) if path)

    config_path = Path(__file__).resolve()
    candidates = (
        Path.cwd() / ".env",
        config_path.parents[2] / ".env",
        config_path.parents[3] / ".env" if len(config_path.parents) > 3 else config_path.parents[2] / ".env",
    )
    seen: set[Path] = set()
    paths: list[Path] = []
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved not in seen:
            seen.add(resolved)
            paths.append(resolved)
    return tuple(paths)
