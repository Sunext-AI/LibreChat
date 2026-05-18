import shutil
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status

from app.auth import current_user_id
from app.config import Settings, get_settings
from app.dependencies import get_jobs, get_parser, get_processor
from app.jobs import JobRepository
from app.metrics import rag_embeds_total
from app.models import EmbedResponse, FILE_ID_PATTERN
from app.pipeline.parser import DocumentParser
from app.pipeline.processor import RagProcessor


router = APIRouter()


@router.post("/embed", response_model=EmbedResponse)
async def embed(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    file_id: str = Form(...),
    entity_id: str | None = Form(default=None),
    storage_metadata: str | None = Form(default=None),
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings),
    parser: DocumentParser = Depends(get_parser),
    jobs: JobRepository = Depends(get_jobs),
    processor: RagProcessor = Depends(get_processor),
) -> EmbedResponse:
    del storage_metadata
    if not FILE_ID_PATTERN.match(file_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid file_id")
    if not file.filename or not parser.is_supported(file.filename):
        rag_embeds_total.labels(status="unsupported").inc()
        return EmbedResponse(
            known_type=False,
            status=False,
            file_id=file_id,
            message="unsupported file type",
        )

    temp_path = await _save_upload(file=file, file_id=file_id, settings=settings)
    await jobs.create(
        file_id=file_id,
        user_id=user_id,
        entity_id=entity_id,
        source_filename=file.filename,
        temp_path=str(temp_path),
    )
    rag_embeds_total.labels(status="scheduled").inc()
    background_tasks.add_task(processor.process, file_id)
    return EmbedResponse(
        known_type=True,
        status=True,
        file_id=file_id,
        message="embedding scheduled",
    )


async def _save_upload(*, file: UploadFile, file_id: str, settings: Settings) -> Path:
    directory = settings.temp_dir / file_id
    directory.mkdir(parents=True, exist_ok=True)
    filename = Path(file.filename or "upload").name
    path = directory / filename
    written = 0
    with path.open("wb") as output:
        while chunk := await file.read(1024 * 1024):
            written += len(chunk)
            if written > settings.max_file_size:
                shutil.rmtree(directory, ignore_errors=True)
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="File exceeds MAX_FILE_SIZE",
                )
            output.write(chunk)
    return path
