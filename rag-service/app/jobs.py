from datetime import UTC, datetime

from motor.motor_asyncio import AsyncIOMotorClient

from app.config import Settings
from app.models import JobRecord, JobStats, JobStatus


ACTIVE_STATUSES: tuple[JobStatus, ...] = ("pending", "parsing", "embedding", "upserting")


class JobRepository:
    def __init__(self, settings: Settings, client: AsyncIOMotorClient | None = None) -> None:
        self.settings = settings
        self.client = client or AsyncIOMotorClient(settings.mongo_uri)
        self.collection = self.client[settings.mongo_database]["rag_jobs"]

    async def create(
        self,
        *,
        file_id: str,
        user_id: str,
        entity_id: str | None,
        source_filename: str,
        temp_path: str,
    ) -> JobRecord:
        now = datetime.now(UTC)
        doc = {
            "_id": file_id,
            "file_id": file_id,
            "user_id": user_id,
            "entity_id": entity_id,
            "source_filename": source_filename,
            "temp_path": temp_path,
            "status": "pending",
            "attempts": 0,
            "error": None,
            "created_at": now,
            "updated_at": now,
        }
        await self.collection.replace_one({"_id": file_id}, doc, upsert=True)
        return JobRecord.model_validate(doc)

    async def set_status(self, file_id: str, status: JobStatus, error: str | None = None) -> None:
        update: dict[str, object] = {
            "$set": {
                "status": status,
                "error": error,
                "updated_at": datetime.now(UTC),
            }
        }
        if status == "parsing":
            update["$inc"] = {"attempts": 1}
        await self.collection.update_one({"_id": file_id}, update)

    async def get(self, file_id: str) -> JobRecord | None:
        doc = await self.collection.find_one({"_id": file_id})
        return JobRecord.model_validate(doc) if doc else None

    async def active_jobs(self) -> list[JobRecord]:
        cursor = self.collection.find(
            {
                "status": {"$in": list(ACTIVE_STATUSES)},
                "attempts": {"$lt": self.settings.job_attempt_limit},
            }
        )
        return [JobRecord.model_validate(doc) async for doc in cursor]

    async def stats(self) -> JobStats:
        pipeline = [{"$group": {"_id": "$status", "count": {"$sum": 1}}}]
        stats = JobStats()
        async for item in self.collection.aggregate(pipeline):
            status = item["_id"]
            if hasattr(stats, status):
                setattr(stats, status, item["count"])
        return stats
