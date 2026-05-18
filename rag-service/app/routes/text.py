import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.auth import current_user_id
from app.config import Settings, get_settings
from app.dependencies import get_parser
from app.models import TextResponse
from app.pipeline.parser import DocumentParser


router = APIRouter()


@router.post("/text", response_model=TextResponse)
async def text(
    file: UploadFile = File(...),
    file_id: str = Form(...),
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings),
    parser: DocumentParser = Depends(get_parser),
) -> TextResponse:
    del user_id
    if not file.filename or not parser.is_supported(file.filename):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported file type")

    directory = settings.temp_dir / file_id / "text"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / Path(file.filename).name
    try:
        written = 0
        with path.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                written += len(chunk)
                if written > settings.max_file_size:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="File exceeds MAX_FILE_SIZE",
                    )
                output.write(chunk)
        parsed = parser.parse(path)
        return TextResponse(text=parsed.text)
    finally:
        shutil.rmtree(directory.parent, ignore_errors=True)

