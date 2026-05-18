import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


FILE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,256}$")


class EmbedResponse(BaseModel):
    known_type: bool
    status: bool
    file_id: str
    message: str


class QueryRequest(BaseModel):
    file_id: str
    query: str = Field(min_length=1)
    k: int = 5
    entity_id: str | None = None

    @field_validator("file_id")
    @classmethod
    def validate_file_id(cls, value: str) -> str:
        if not FILE_ID_PATTERN.match(value):
            raise ValueError("file_id contains unsupported characters")
        return value

    @field_validator("k")
    @classmethod
    def clamp_k(cls, value: int) -> int:
        return max(1, min(value, 50))


class DocumentInfo(BaseModel):
    metadata: dict[str, int | str | None]
    page_content: str


QueryResponse = list[tuple[DocumentInfo, float]]


class DeleteResponse(BaseModel):
    deleted: int


class TextResponse(BaseModel):
    text: str


JobStatus = Literal["pending", "parsing", "embedding", "upserting", "done", "failed"]


class JobRecord(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(alias="_id")
    user_id: str
    file_id: str
    entity_id: str | None = None
    source_filename: str
    temp_path: str | None = None
    status: JobStatus
    attempts: int = 0
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class JobStats(BaseModel):
    pending: int = 0
    parsing: int = 0
    embedding: int = 0
    upserting: int = 0
    done: int = 0
    failed: int = 0

