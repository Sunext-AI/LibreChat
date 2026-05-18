import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

from app.config import get_settings
from app.jobs import JobRepository
from app.pipeline.chunker import DocumentChunker
from app.pipeline.embedder import AzureEmbedder
from app.pipeline.parser import DocumentParser
from app.pipeline.processor import RagProcessor
from app.routes import documents, embed, health, jobs, query, text
from app.store.qdrant import QdrantStore


logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    parser = DocumentParser()
    store = QdrantStore(settings)
    jobs_repo = JobRepository(settings)

    app.state.settings = settings
    app.state.parser = parser
    app.state.chunker = DocumentChunker()
    app.state.store = store
    app.state.jobs = jobs_repo

    store.bootstrap()
    if settings.docling_warmup:
        parser.warmup()
    asyncio.create_task(_resume_jobs(app))

    yield


app = FastAPI(title="LibreChat RAG Service", version="0.1.0", lifespan=lifespan)
app.include_router(health.router)
app.include_router(embed.router)
app.include_router(query.router)
app.include_router(documents.router)
app.include_router(text.router)
app.include_router(jobs.router)

Instrumentator().instrument(app).expose(app)


async def _resume_jobs(app: FastAPI) -> None:
    try:
        active_jobs = await app.state.jobs.active_jobs()
        if not active_jobs:
            return
        processor = RagProcessor(
            jobs=app.state.jobs,
            parser=app.state.parser,
            chunker=app.state.chunker,
            embedder=AzureEmbedder(app.state.settings),
            store=app.state.store,
        )
        app.state.processor = processor
        await asyncio.gather(*(processor.process(job.file_id) for job in active_jobs))
    except Exception as exc:
        logger.exception("rag_resume_jobs_failed", error=str(exc))
