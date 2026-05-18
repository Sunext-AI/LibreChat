from pathlib import Path

import structlog

from app.jobs import JobRepository
from app.pipeline.chunker import DocumentChunker
from app.pipeline.embedder import AzureEmbedder
from app.pipeline.parser import DocumentParser
from app.metrics import rag_embeds_total, rag_jobs_failed_total
from app.store.qdrant import QdrantStore


logger = structlog.get_logger(__name__)


class RagProcessor:
    def __init__(
        self,
        *,
        jobs: JobRepository,
        parser: DocumentParser,
        chunker: DocumentChunker,
        embedder: AzureEmbedder,
        store: QdrantStore,
    ) -> None:
        self.jobs = jobs
        self.parser = parser
        self.chunker = chunker
        self.embedder = embedder
        self.store = store

    async def process(self, file_id: str) -> None:
        job = await self.jobs.get(file_id)
        if job is None:
            logger.warning("rag_job_missing", file_id=file_id)
            return

        temp_path = Path(job.temp_path or "")
        try:
            if not temp_path.exists():
                raise FileNotFoundError(f"Temporary file is missing: {temp_path}")

            await self.jobs.set_status(file_id, "parsing")
            parsed = self.parser.parse(temp_path)
            chunks = self.chunker.chunk(parsed)
            if not chunks:
                raise ValueError("No text chunks were extracted")

            await self.jobs.set_status(file_id, "embedding")
            vectors = await self.embedder.embed_texts([chunk.text for chunk in chunks])

            await self.jobs.set_status(file_id, "upserting")
            self.store.upsert_chunks(
                file_id=file_id,
                user_id=job.user_id,
                entity_id=job.entity_id,
                source=job.source_filename,
                chunks=chunks,
                vectors=vectors,
            )

            await self.jobs.set_status(file_id, "done")
            rag_embeds_total.labels(status="done").inc()
            logger.info("rag_job_done", file_id=file_id, chunks=len(chunks))
        except Exception as exc:
            await self.jobs.set_status(file_id, "failed", error=str(exc))
            rag_embeds_total.labels(status="failed").inc()
            rag_jobs_failed_total.inc()
            logger.exception("rag_job_failed", file_id=file_id, error=str(exc))
        finally:
            self._cleanup(temp_path)

    def _cleanup(self, path: Path) -> None:
        try:
            if path.exists():
                path.unlink()
            if path.parent.exists() and not any(path.parent.iterdir()):
                path.parent.rmdir()
        except Exception:
            logger.warning("rag_temp_cleanup_failed", path=str(path))
