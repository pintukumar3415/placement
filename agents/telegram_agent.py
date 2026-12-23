import asyncio
from html import escape
from typing import List, Optional

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.error import RetryAfter, TelegramError

from config.settings import get_settings
from models.job import DailyStats, VerifiedJob
from services.database import DatabaseService
from utils.logger import get_logger

logger = get_logger("agents.telegram")


class TelegramNotificationAgent:
    """
    Agent 10: Formats and delivers verified top recommendations to Telegram
    with inline Apply Now buttons, atomic slot reservation, and daily reports.
    """

    def __init__(self, db: Optional[DatabaseService] = None) -> None:
        self.settings = get_settings()
        self.db = db or DatabaseService()
        self.token = (self.settings.TELEGRAM_BOT_TOKEN or "").strip()
        self.chat_id = (self.settings.target_telegram_chat_id or "").strip()

    def format_job_message(self, job: VerifiedJob, rank_index: int) -> str:
        req_skills = ", ".join(job.eligibility.required_skills) or "See official job description"
        matched = ", ".join(job.eligibility.matched_skills) or "Core CS & Programming"
        missing = ", ".join(job.eligibility.missing_skills) or "None identified"
        salary_src = job.salary.source_url or "Not Applicable"
        deadline = job.raw.deadline_raw or (job.raw.deadline.strftime("%d %b %Y") if job.raw.deadline else "Not Available")

        return (
            f"🚀 <b>TOP JOB RECOMMENDATION #{rank_index:02d}</b>\n\n"
            f"🏢 <b>Company:</b> {escape(job.raw.company)}\n"
            f"💼 <b>Job Role:</b> {escape(job.raw.title)}\n"
            f"💰 <b>Expected Salary:</b> {escape(job.salary.display_text)}\n"
            f"🎓 <b>Qualification:</b> {escape(job.eligibility.qualification_text)}\n"
            f"📅 <b>Eligible Batch:</b> {escape(job.eligibility.eligible_batch)}\n"
            f"👨‍💻 <b>Experience:</b> {escape(job.eligibility.experience_text)}\n"
            f"📍 <b>Location:</b> {escape(job.raw.location)}\n"
            f"🏠 <b>Work Mode:</b> {escape(job.raw.work_mode)}\n"
            f"📋 <b>Job Type:</b> {escape(job.raw.job_type)}\n"
            f"🕒 <b>Posted:</b> {escape(job.freshness.posted_label)}\n"
            f"⏳ <b>Last Date:</b> {escape(deadline)}\n"
            f"🎯 <b>Profile Match:</b> {job.score.total_score:g}/100\n\n"
            f"🛠 <b>Required Skills:</b>\n{escape(req_skills)}\n\n"
            f"✅ <b>Matched Skills:</b>\n{escape(matched)}\n\n"
            f"⚠️ <b>Missing Skills:</b>\n{escape(missing)}\n\n"
            f"⭐ <b>Why Recommended:</b>\n{escape(job.score.reason[:500])}\n\n"
            f"📝 <b>About Job:</b>\n{escape(job.score.concise_job_summary[:500])}\n\n"
            f"🏢 <b>About Company:</b>\n{escape(job.company_info.description[:300])}\n\n"
            f"🛡 <b>Verification Status:</b>\nVerified Active Vacancy\n\n"
            f"🔗 <b>Direct Apply:</b>\n{escape(job.verification.final_apply_url)}\n"
            f"🌐 <b>Company Website:</b>\n{escape(job.company_info.website)}\n"
            f"🔍 <b>Job Source:</b>\n{escape(job.raw.source_platform)}\n"
            f"💰 <b>Salary Source:</b>\n{escape(salary_src)}\n\n"
            f"━━━━━━━━━━━━━━━━━━"
        )

    def build_inline_keyboard(self, job: VerifiedJob) -> InlineKeyboardMarkup:
        apply_url = job.verification.final_apply_url
        source_url = job.raw.source_url or apply_url
        careers_url = job.company_info.career_page or apply_url
        buttons = [
            [InlineKeyboardButton("Apply Now", url=apply_url)],
            [
                InlineKeyboardButton("Full Job Description", url=source_url),
                InlineKeyboardButton("Company Careers", url=careers_url),
            ],
        ]
        return InlineKeyboardMarkup(buttons)

    def format_daily_report(self, stats: DailyStats) -> str:
        avg_score = round(stats.total_score_sum / stats.recommended_jobs, 1) if stats.recommended_jobs else 0.0
        return (
            f"📊 <b>DAILY PLACEMENT REPORT</b>\n\n"
            f"📅 <b>Date:</b> {escape(stats.date)}\n"
            f"🔍 <b>Jobs Discovered:</b> {stats.jobs_discovered}\n"
            f"✅ <b>Verified Jobs:</b> {stats.verified_jobs}\n"
            f"🎓 <b>Eligible Fresher Jobs:</b> {stats.eligible_fresher_jobs}\n"
            f"🚀 <b>Recommended Jobs:</b> {stats.recommended_jobs}\n"
            f"🏢 <b>MNC Opportunities:</b> {stats.mnc_opportunities}\n"
            f"💰 <b>Jobs With Salary Information:</b> {stats.jobs_with_salary}\n"
            f"⭐ <b>Average Recommendation Score:</b> {avg_score}/100\n"
            f"🚫 <b>Duplicate Jobs Removed:</b> {stats.duplicates_removed}\n"
            f"❌ <b>Invalid Jobs Removed:</b> {stats.invalid_jobs_removed}\n"
            f"🎯 <b>Daily Target:</b> Approximately {self.settings.TARGET_DAILY_JOBS} high-quality jobs"
        )

    async def test_connection(self) -> bool:
        if not self.token or not self.chat_id:
            logger.error("TELEGRAM_BOT_TOKEN or TELEGRAM_CHANNEL_ID/TELEGRAM_CHAT_ID is missing.")
            return False
        try:
            async with Bot(token=self.token) as bot:
                me = await bot.get_me()
                chat = await bot.get_chat(self.chat_id)
                if chat.type == "channel":
                    member = await bot.get_chat_member(chat.id, me.id)
                    if member.status != "creator" and not getattr(member, "can_post_messages", False):
                        logger.error("Bot lacks channel posting permissions")
                        return False
                logger.info(f"Connected to Telegram Bot @{me.username}; target chat accessible")
                return True
        except (TelegramError, ValueError) as exc:
            logger.error(f"Telegram connectivity failed: {type(exc).__name__}")
            return False

    async def _send_with_retry(self, bot: Bot, text: str, reply_markup: Optional[InlineKeyboardMarkup] = None) -> Optional[int]:
        for attempt in range(3):
            try:
                msg = await bot.send_message(
                    chat_id=self.chat_id,
                    text=text,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                    reply_markup=reply_markup,
                )
                return msg.message_id
            except RetryAfter as exc:
                await asyncio.sleep(float(exc.retry_after) + 1.0)
            except TelegramError as exc:
                logger.error(f"Telegram send error (attempt {attempt + 1}): {type(exc).__name__}")
                await asyncio.sleep(2.0 * (attempt + 1))
        return None

    async def send_recommendations(self, jobs: List[VerifiedJob], dry_run: bool = False) -> int:
        max_per_run = self.settings.MAX_JOBS_PER_RUN
        max_daily = self.settings.MAX_DAILY_JOBS

        to_send = jobs[:max_per_run]
        if not to_send:
            logger.info("No eligible verified jobs to send.")
            return 0

        if dry_run:
            for idx, job in enumerate(to_send, start=1):
                logger.info(f"[DRY-RUN] Would send #{idx}: {job.raw.company} - {job.raw.title} ({job.score.total_score}/100)")
            return len(to_send)

        if not self.token or not self.chat_id:
            logger.error("Cannot send Telegram notifications: missing bot token or chat/channel ID.")
            return 0

        bot = Bot(token=self.token)
        sent_count = 0

        for idx, job in enumerate(to_send, start=1):
            if not self.db.reserve_notification_slot(job, max_daily_jobs=max_daily):
                logger.info(f"Skipping '{job.raw.title}' at {job.raw.company}: duplicate or daily limit ({max_daily}) reached.")
                continue

            text = self.format_job_message(job, idx)
            markup = self.build_inline_keyboard(job)
            msg_id = await self._send_with_retry(bot, text, reply_markup=markup)
            if msg_id is not None:
                self.db.mark_notification_sent(job.content_hash, msg_id)
                job.notification_status = "sent"
                job.telegram_message_id = msg_id
                self.db.save_verified_job(job)
                sent_count += 1
                await asyncio.sleep(1.0)
            else:
                self.db.release_notification_slot(job.content_hash)

        return sent_count

    async def send_daily_report(self, stats: DailyStats, dry_run: bool = False) -> bool:
        text = self.format_daily_report(stats)
        if dry_run:
            logger.info(f"[DRY-RUN] Daily Report:\n{text}")
            return True
        if not self.token or not self.chat_id:
            return False
        bot = Bot(token=self.token)
        msg_id = await self._send_with_retry(bot, text)
        return msg_id is not None
