from pydantic import BaseModel, Field, field_validator


class Citation(BaseModel):
    title: str | None = None
    source_path: str | None = None
    department: str | None = None
    document_type: str | None = None
    version: str | None = None
    effective_date: str | None = None
    chunk_index: int | None = None


class SearchHit(BaseModel):
    text: str
    score: float
    title: str | None = None
    department: str | None = None
    document_type: str | None = None
    source_type: str | None = None
    status: str | None = None
    version: str | None = None
    effective_date: str | None = None
    source_path: str | None = None
    chunk_index: int | None = None
    citation: Citation


class SearchResponse(BaseModel):
    query: str
    filters: dict[str, str | int | None]
    results: list[SearchHit]


class PolicyFilters(BaseModel):
    departments: list[str]
    document_types: list[str]
    source_types: list[str]
    statuses: dict[str, int]


class DocumentChunk(BaseModel):
    chunk_index: int
    text: str
    score: float | None = None


class DocumentResponse(BaseModel):
    source_path: str
    title: str | None = None
    department: str | None = None
    document_type: str | None = None
    source_type: str | None = None
    status: str | None = None
    version: str | None = None
    effective_date: str | None = None
    chunks: list[DocumentChunk]


class PolicySearchRequest(BaseModel):
    query: str = Field(min_length=1)
    department: str | None = None
    document_type: str | None = None
    source_type: str | None = None

    @field_validator("query")
    @classmethod
    def clean_query(cls, value: str) -> str:
        query = value.strip()
        if not query:
            raise ValueError("query is required")
        return query
