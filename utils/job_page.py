"""Read employer-published JobPosting data, never search snippet dates."""
import json
import re
from typing import Iterator
from datetime import timezone

from bs4 import BeautifulSoup

from models.job import RawJob
from utils.date_utils import parse_posting_date
from utils.text_utils import strip_html


def _nodes(value) -> Iterator[dict]:
    if isinstance(value, list):
        for item in value:
            yield from _nodes(item)
    elif isinstance(value, dict):
        types = value.get("@type", [])
        if "JobPosting" in ([types] if isinstance(types, str) else types if isinstance(types, list) else []):
            yield value
        yield from _nodes(value.get("@graph", []))


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.casefold())) - {"the", "inc", "ltd", "limited", "pvt", "private", "company"}


def same_identity(expected: str, actual: str) -> bool:
    a, b = _tokens(expected), _tokens(actual)
    return bool(a and b and len(a & b) / max(len(a), len(b)) >= 0.75)


def same_company(expected: str, actual: str) -> bool:
    from config.settings import load_companies
    for entries in load_companies().get("categories", {}).values():
        for entry in entries:
            if entry["name"].casefold() == expected.casefold():
                return any(same_identity(alias, actual) for alias in [expected, *entry.get("aliases", [])])
    return same_identity(expected, actual)


def iter_job_postings(html: str) -> Iterator[dict]:
    soup = BeautifulSoup(html, "lxml")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.get_text())
        except (ValueError, TypeError):
            continue
        yield from _nodes(data)


def find_job_posting(html: str, job: RawJob) -> dict | None:
    for item in iter_job_postings(html):
        org = item.get("hiringOrganization") or {}
        name = org.get("name", "") if isinstance(org, dict) else ""
        title = item.get("title") or ""
        if isinstance(name, str) and isinstance(title, str) and same_company(job.company, name) and same_identity(job.title, title):
            return item
    return None


def enrich_from_posting(job: RawJob, posting: dict) -> None:
    # Prefer earlier evidence when sources disagree: never refresh an old job.
    date = parse_posting_date(posting.get("datePosted") or "")
    existing = job.posted_at
    if existing and existing.tzinfo is None:
        existing = existing.replace(tzinfo=timezone.utc)
    if date and (not existing or date < existing):
        job.posted_at = date
        job.posted_raw = str(posting["datePosted"])
    deadline = parse_posting_date(posting.get("validThrough") or "")
    existing_deadline = job.deadline
    if existing_deadline and existing_deadline.tzinfo is None:
        existing_deadline = existing_deadline.replace(tzinfo=timezone.utc)
    if deadline and (not existing_deadline or deadline < existing_deadline):
        job.deadline = deadline
        job.deadline_raw = str(posting["validThrough"])
    desc = posting.get("description")
    if isinstance(desc, str) and desc:
        text = strip_html(desc)
        if text and text not in job.description:
            job.description = (job.description + "\n" + text).strip()[:24000]
    job.raw_metadata["structured_job_posting"] = True
