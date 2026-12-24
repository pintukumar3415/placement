from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pymongo import ASCENDING, MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

from config.settings import get_settings
from models.job import AgentRunSummary, DailyStats, VerifiedJob
from utils.date_utils import today_ist_str
from utils.logger import get_logger

logger = get_logger("services.database")

REQUIRED_COLLECTIONS = [
    "jobs",
    "companies",
    "verified_jobs",
    "job_sources",
    "sent_notifications",
    "daily_statistics",
    "agent_runs",
    "salary_cache",
    "settings",
    "errors",
]


class DatabaseService:
    """
    MongoDB Atlas persistence layer with atomic notification reservations,
    unique deduplication indexes, and an in-memory fallback for offline tests.
    """

    def __init__(self, uri: Optional[str] = None, db_name: Optional[str] = None) -> None:
        settings = get_settings()
        self.uri = uri if uri is not None else settings.MONGODB_URI
        self.db_name = db_name or settings.MONGODB_DB_NAME
        self.client: Optional[MongoClient] = None
        self.db = None
        self._in_memory_mode = False

        # In-memory fallback stores
        self._mem_reservations: Dict[str, tuple[str, str, str]] = {}
        self._mem_sent_hashes: set[str] = set()
        self._mem_sent_urls: set[str] = set()
        self._mem_sent_company_ids: set[str] = set()
        self._mem_daily_counts: Dict[str, int] = {}
        self._mem_daily_stats: Dict[str, Dict[str, Any]] = {}
        self._mem_salary_cache: Dict[str, Dict[str, Any]] = {}
        self._mem_ai_cache: Dict[str, Dict[str, Any]] = {}

        if self.uri:
            self.connect()
        else:
            self._in_memory_mode = True
            logger.info("MONGODB_URI not configured; running with in-memory store.")

    def connect(self) -> bool:
        if not self.uri:
            self._in_memory_mode = True
            return False
        try:
            self.client = MongoClient(self.uri, serverSelectionTimeoutMS=8000)
            self.client.admin.command("ping")
            self.db = self.client[self.db_name]
            self._in_memory_mode = False
            self.ensure_collections_and_indexes()
            logger.info(f"Connected to MongoDB Atlas database '{self.db_name}'.")
            return True
        except Exception as exc:
            logger.error(f"MongoDB connection failed: {exc}")
            self._in_memory_mode = True
            return False

    def ping(self) -> bool:
        if self._in_memory_mode or not self.client:
            return False
        try:
            self.client.admin.command("ping")
            return True
        except Exception:
            return False

    def ensure_collections_and_indexes(self) -> None:
        if self._in_memory_mode or self.db is None:
            return
        existing = set(self.db.list_collection_names())
        for col in REQUIRED_COLLECTIONS:
            if col not in existing:
                try:
                    self.db.create_collection(col)
                except Exception:
                    pass

        self.db["sent_notifications"].create_index([("content_hash", ASCENDING)], unique=True)
        self.db["sent_notifications"].create_index([("canonical_url", ASCENDING)], unique=True)
        self.db["sent_notifications"].create_index(
            [("company_norm", ASCENDING), ("official_job_id", ASCENDING)],
            unique=True,
            partialFilterExpression={"official_job_id": {"$gt": ""}},
        )
        self.db["verified_jobs"].create_index([("content_hash", ASCENDING)], unique=True)
        self.db["jobs"].create_index([("canonical_url", ASCENDING)], unique=True)
        self.db["daily_statistics"].create_index([("date", ASCENDING)], unique=True)
        self.db["salary_cache"].create_index([("cache_key", ASCENDING)], unique=True)

    def is_duplicate_sent(self, content_hash: str, canonical_url: str, company: str, official_job_id: str) -> bool:
        company_norm = company.strip().lower()
        if self._in_memory_mode or self.db is None:
            if content_hash and content_hash in self._mem_sent_hashes:
                return True
            if canonical_url and canonical_url in self._mem_sent_urls:
                return True
            if official_job_id and f"{company_norm}:{official_job_id}" in self._mem_sent_company_ids:
                return True
            return False

        query_or: List[Dict[str, Any]] = []
        if content_hash:
            query_or.append({"content_hash": content_hash})
        if canonical_url:
            query_or.append({"canonical_url": canonical_url})
        if official_job_id:
            query_or.append({"company_norm": company_norm, "official_job_id": official_job_id})
        if not query_or:
            return False
        return self.db["sent_notifications"].find_one({"$or": query_or}, {"_id": 1}) is not None

    def get_daily_sent_count(self, date_str: Optional[str] = None) -> int:
        d = date_str or today_ist_str()
        if self._in_memory_mode or self.db is None:
            return self._mem_daily_counts.get(d, 0)
        doc = self.db["daily_statistics"].find_one({"date": d}, {"recommended_jobs": 1})
        return int(doc.get("recommended_jobs", 0)) if doc else 0

    def reserve_notification_slot(
        self,
        job: VerifiedJob,
        max_daily_jobs: int,
        date_str: Optional[str] = None,
    ) -> bool:
        """
        Atomically reserves a daily notification slot and records the job as reserved
        so concurrent runs cannot duplicate a job or exceed max_daily_jobs.
        """
        d = date_str or today_ist_str()
        company_norm = job.raw.company.strip().lower()
        official_id = job.verification.official_job_id or job.raw.job_id or ""

        if self._in_memory_mode or self.db is None:
            if self.is_duplicate_sent(job.content_hash, job.canonical_url, job.raw.company, official_id):
                return False
            current = self._mem_daily_counts.get(d, 0)
            if current >= max_daily_jobs:
                return False
            self._mem_daily_counts[d] = current + 1
            self._mem_reservations[job.content_hash] = (d, job.canonical_url, f"{company_norm}:{official_id}" if official_id else "")
            if job.content_hash:
                self._mem_sent_hashes.add(job.content_hash)
            if job.canonical_url:
                self._mem_sent_urls.add(job.canonical_url)
            if official_id:
                self._mem_sent_company_ids.add(f"{company_norm}:{official_id}")
            return True

        # Atomic daily cap check & increment
        try:
            updated = self.db["daily_statistics"].find_one_and_update(
                {
                    "date": d,
                    "$or": [
                        {"recommended_jobs": {"$lt": max_daily_jobs}},
                        {"recommended_jobs": {"$exists": False}},
                    ],
                },
                {"$inc": {"recommended_jobs": 1}},
                upsert=True,
                return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError:
            return False
        if not updated or updated.get("recommended_jobs", 0) > max_daily_jobs:
            # Rollback if upsert raced past limit
            self.db["daily_statistics"].update_one({"date": d}, {"$inc": {"recommended_jobs": -1}})
            return False

        doc = {
            "content_hash": job.content_hash,
            "canonical_url": job.canonical_url,
            "company": job.raw.company,
            "company_norm": company_norm,
            "official_job_id": official_id,
            "title": job.raw.title,
            "date": d,
            "status": "reserved",
            "created_at": datetime.now(timezone.utc),
        }
        try:
            self.db["sent_notifications"].insert_one(doc)
            return True
        except DuplicateKeyError:
            self.db["daily_statistics"].update_one({"date": d}, {"$inc": {"recommended_jobs": -1}})
            return False

    def mark_notification_sent(self, content_hash: str, telegram_message_id: Optional[int]) -> None:
        if self._in_memory_mode or self.db is None:
            self._mem_reservations.pop(content_hash, None)
            return
        self.db["sent_notifications"].update_one(
            {"content_hash": content_hash},
            {
                "$set": {
                    "status": "sent",
                    "telegram_message_id": telegram_message_id,
                    "notified_at": datetime.now(timezone.utc),
                }
            },
        )

    def mark_notification_uncertain(self, content_hash: str) -> None:
        # Keep unique reservation and daily cap to avoid duplicate posting.
        if self._in_memory_mode or self.db is None:
            self._mem_reservations.pop(content_hash, None)
            return
        self.db["sent_notifications"].update_one(
            {"content_hash": content_hash, "status": "reserved"},
            {"$set": {"status": "delivery_uncertain", "updated_at": datetime.now(timezone.utc)}},
        )

    def release_notification_slot(self, content_hash: str, date_str: Optional[str] = None) -> None:
        d = date_str or today_ist_str()
        if self._in_memory_mode or self.db is None:
            reservation = self._mem_reservations.pop(content_hash, None)
            if reservation is None:
                return
            d, url, company_id = reservation
            self._mem_sent_hashes.discard(content_hash)
            self._mem_sent_urls.discard(url)
            self._mem_sent_company_ids.discard(company_id)
            if self._mem_daily_counts.get(d, 0) > 0:
                self._mem_daily_counts[d] -= 1
            return
        res = self.db["sent_notifications"].find_one_and_delete({"content_hash": content_hash, "status": "reserved"})
        if res:
            self.db["daily_statistics"].update_one({"date": res["date"]}, {"$inc": {"recommended_jobs": -1}})

    def save_verified_job(self, job: VerifiedJob) -> None:
        if self._in_memory_mode or self.db is None:
            return
        payload = job.model_dump(mode="json")
        self.db["verified_jobs"].update_one(
            {"content_hash": job.content_hash},
            {"$set": payload},
            upsert=True,
        )

    def update_daily_stats(self, stats: DailyStats) -> None:
        if self._in_memory_mode or self.db is None:
            self._mem_daily_stats[stats.date] = stats.model_dump(mode="json")
            return
        self.db["daily_statistics"].update_one(
            {"date": stats.date},
            {
                "$inc": {
                    "jobs_discovered": stats.jobs_discovered,
                    "verified_jobs": stats.verified_jobs,
                    "eligible_fresher_jobs": stats.eligible_fresher_jobs,
                    "mnc_opportunities": stats.mnc_opportunities,
                    "jobs_with_salary": stats.jobs_with_salary,
                    "total_score_sum": stats.total_score_sum,
                    "duplicates_removed": stats.duplicates_removed,
                    "invalid_jobs_removed": stats.invalid_jobs_removed,
                    "runs_completed": 1,
                    "too_old": stats.too_old,
                    "unknown_date": stats.unknown_date,
                    "eligibility_rejected": stats.eligibility_rejected,
                    "history_matches": stats.history_matches,
                }
            },
            upsert=True,
        )

    def get_daily_stats(self, date_str: Optional[str] = None) -> DailyStats:
        d = date_str or today_ist_str()
        if self._in_memory_mode or self.db is None:
            raw = self._mem_daily_stats.get(d)
            return DailyStats(**raw) if raw else DailyStats(date=d)
        doc = self.db["daily_statistics"].find_one({"date": d}, {"_id": 0}) or {"date": d}
        # Reservation count is used for limit enforcement, not delivery reports.
        doc["recommended_jobs"] = self.db["sent_notifications"].count_documents({"date": d, "status": "sent"})
        return DailyStats(**doc)

    def save_agent_run(self, run: AgentRunSummary) -> None:
        if self._in_memory_mode or self.db is None:
            return
        self.db["agent_runs"].update_one(
            {"run_id": run.run_id},
            {"$set": run.model_dump(mode="json")},
            upsert=True,
        )

    def get_cached_salary(self, cache_key: str) -> Optional[Dict[str, Any]]:
        if self._in_memory_mode or self.db is None:
            return self._mem_salary_cache.get(cache_key)
        doc = self.db["salary_cache"].find_one({"cache_key": cache_key}, {"_id": 0})
        return doc

    def set_cached_salary(self, cache_key: str, data: Dict[str, Any]) -> None:
        payload = {**data, "cache_key": cache_key, "updated_at": datetime.now(timezone.utc).isoformat()}
        if self._in_memory_mode or self.db is None:
            self._mem_salary_cache[cache_key] = payload
            return
        self.db["salary_cache"].update_one(
            {"cache_key": cache_key},
            {"$set": payload},
            upsert=True,
        )

    def log_error(self, component: str, message: str) -> None:
        logger.error(f"[{component}] {message}")
        if self._in_memory_mode or self.db is None:
            return
        try:
            self.db["errors"].insert_one(
                {"component": component, "message": message, "timestamp": datetime.now(timezone.utc)}
            )
        except Exception:
            pass
