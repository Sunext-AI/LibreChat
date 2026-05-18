from fastapi import Request

from app.config import Settings
from app.jobs import JobRepository
from app.pipeline.chunker import DocumentChunker
from app.pipeline.embedder import AzureEmbedder
from app.pipeline.parser import DocumentParser
from app.pipeline.processor import RagProcessor
from app.store.qdrant import QdrantStore


def get_settings_from_app(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> QdrantStore:
    return request.app.state.store


def get_jobs(request: Request) -> JobRepository:
    return request.app.state.jobs


def get_parser(request: Request) -> DocumentParser:
    return request.app.state.parser


def get_chunker(request: Request) -> DocumentChunker:
    return request.app.state.chunker


def get_embedder(request: Request) -> AzureEmbedder:
    if not hasattr(request.app.state, "embedder"):
        request.app.state.embedder = AzureEmbedder(request.app.state.settings)
    return request.app.state.embedder


def get_processor(request: Request) -> RagProcessor:
    if not hasattr(request.app.state, "processor"):
        request.app.state.processor = RagProcessor(
            jobs=request.app.state.jobs,
            parser=request.app.state.parser,
            chunker=request.app.state.chunker,
            embedder=get_embedder(request),
            store=request.app.state.store,
        )
    return request.app.state.processor

