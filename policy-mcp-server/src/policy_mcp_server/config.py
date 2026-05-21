from functools import lru_cache
import os
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ENV_FILE_OPTIONS = ("POLICY_ENV_FILE", "ENV_FILE")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", env_file_encoding="utf-8")

    host: str = Field(default="0.0.0.0", alias="POLICY_MCP_HOST")
    port: int = Field(default=8002, alias="POLICY_MCP_PORT")
    qdrant_url: str = Field(default="http://qdrant:6333", alias="QDRANT_URL")
    qdrant_api_key: str | None = Field(default=None, alias="QDRANT_API_KEY")
    collection: str = Field(default="librechat_shared_kb", alias="POLICY_QDRANT_COLLECTION")
    entity_id: str = Field(default="company-policy", alias="POLICY_ENTITY_ID")
    data_dir: Path = Field(default=Path("rag-data-test/md"), alias="POLICY_DATA_DIR")
    default_top_k: int = Field(default=6, alias="POLICY_DEFAULT_TOP_K")
    max_top_k: int = Field(default=20, alias="POLICY_MAX_TOP_K")
    chunk_words: int = Field(default=512, alias="POLICY_CHUNK_WORDS")
    min_chars: int = Field(default=200, alias="POLICY_MIN_CHARS")
    max_file_size_bytes: int = Field(default=0, alias="POLICY_MAX_FILE_SIZE_BYTES")
    rag_openai_api_key: str | None = Field(default=None, alias="RAG_OPENAI_API_KEY")
    rag_openai_baseurl: str | None = Field(default=None, alias="RAG_OPENAI_BASEURL")
    azure_openai_api_key: str | None = Field(default=None, alias="AZURE_OPENAI_API_KEY")
    azure_openai_endpoint: str | None = Field(default=None, alias="AZURE_OPENAI_ENDPOINT")
    openai_api_version: str = Field(default="2024-02-01", alias="OPENAI_API_VERSION")
    embeddings_model: str = Field(default="text-embedding-3-small", alias="EMBEDDINGS_MODEL")
    embedding_dimensions: int = Field(default=1536, alias="EMBEDDING_DIMENSIONS")

    @property
    def embedding_api_key(self) -> str:
        api_key = self.rag_openai_api_key or self.azure_openai_api_key
        if not api_key:
            raise ValueError("RAG_OPENAI_API_KEY or AZURE_OPENAI_API_KEY is required")
        return api_key

    @property
    def embedding_base_url(self) -> str:
        endpoint = self.azure_openai_endpoint or self.rag_openai_baseurl
        if not endpoint:
            raise ValueError("AZURE_OPENAI_ENDPOINT or RAG_OPENAI_BASEURL is required")
        return endpoint.rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings(_env_file=env_file_paths())


def env_file_paths() -> tuple[Path, ...]:
    explicit = next((os.getenv(name) for name in ENV_FILE_OPTIONS if os.getenv(name)), None)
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
