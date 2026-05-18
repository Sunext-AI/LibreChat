from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import current_user_id
from app.dependencies import get_jobs
from app.jobs import JobRepository
from app.models import JobRecord, JobStats


router = APIRouter(prefix="/jobs")


@router.get("/stats", response_model=JobStats)
async def stats(
    user_id: str = Depends(current_user_id),
    jobs: JobRepository = Depends(get_jobs),
) -> JobStats:
    del user_id
    return await jobs.stats()


@router.get("/{file_id}", response_model=JobRecord)
async def get_job(
    file_id: str,
    user_id: str = Depends(current_user_id),
    jobs: JobRepository = Depends(get_jobs),
) -> JobRecord:
    del user_id
    job = await jobs.get(file_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job

