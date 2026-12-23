"""Discover candidate URLs via search; trust only employer-hosted JobPosting data."""
import asyncio
from urllib.parse import urlsplit

from config.settings import load_companies
from models.job import RawJob
from services.http_client import http_client
from sources.linkedin_search_api_source import LinkedInSearchAPISource, _resolve_provider_chain
from utils.job_page import iter_job_postings, same_identity, enrich_from_posting
from utils.url_utils import canonicalize_url, is_valid_official_apply_url
from utils.logger import get_logger

logger = get_logger("sources.official_search")


def employer_for_url(url: str) -> str:
    try:
        p = urlsplit(url)
    except ValueError:
        return ""
    host = p.hostname or ""
    parts = p.path.strip("/").split("/")
    cfg = load_companies()
    ats_hosts = {
        "boards.greenhouse.io": "greenhouse", "job-boards.greenhouse.io": "greenhouse",
        "jobs.lever.co": "lever", "jobs.ashbyhq.com": "ashby",
        "jobs.smartrecruiters.com": "smartrecruiters",
    }
    if host in ats_hosts and parts:
        for entry in cfg.get("public_ats_boards", {}).get(ats_hosts[host], []):
            if parts[0].casefold() == entry["slug"].casefold():
                return entry["company"]
    for entries in cfg.get("categories", {}).values():
        for entry in entries:
            career_host = urlsplit(entry.get("career_url", "")).hostname
            if career_host and host == career_host and is_valid_official_apply_url(url, entry["name"])[0]:
                return entry["name"]
    return ""


def _location(posting):
    loc = posting.get("jobLocation", [])
    if isinstance(loc, dict):
        loc = [loc]
    places = []
    for item in loc if isinstance(loc, list) else []:
        if not isinstance(item, dict):
            continue
        addr = item.get("address", {})
        if not isinstance(addr, dict):
            continue
        country = addr.get("addressCountry", "")
        if isinstance(country, dict):
            country = country.get("name", "")
        if country == "IN":
            country = "India"
        places.append(", ".join(str(x) for x in (addr.get("addressLocality"), addr.get("addressRegion"), country) if x))
    return "; ".join(filter(None, places))


async def resolve_official_url(url: str) -> RawJob | None:
    company = employer_for_url(url)
    if not company or not is_valid_official_apply_url(url, company)[0]:
        return None
    status, final, html = await http_client.get_text(url)
    if status != 200 or employer_for_url(final) != company or not is_valid_official_apply_url(final, company)[0]:
        return None
    for posting in iter_job_postings(html):
        org = posting.get("hiringOrganization") or {}
        title = posting.get("title")
        if not isinstance(org, dict) or not isinstance(org.get("name"), str) or not isinstance(title, str):
            continue
        if not same_identity(company, org["name"]):
            continue
        job = RawJob(title=title, company=company, location=_location(posting) or "Not specified",
                     source_platform="Official employer search", source_url=final,
                     apply_url=final, is_mnc_direct=True, job_type=str(posting.get("employmentType") or "Not specified"))
        enrich_from_posting(job, posting)
        if job.posted_at and job.description:
            return job
    return None


async def discover_official_jobs() -> list[RawJob]:
    chain = _resolve_provider_chain()
    if not chain:
        return []
    source = LinkedInSearchAPISource()
    queries = [
        '(site:jobs.lever.co OR site:job-boards.greenhouse.io OR site:jobs.smartrecruiters.com) India fresher graduate software engineer intern',
        '(site:jobs.ashbyhq.com OR site:amazon.jobs OR site:careers.qualcomm.com) India associate AI machine learning data engineer graduate intern',
    ]
    urls = set()
    for query in queries:
        for provider, key in chain:
            items = await (source._search_tavily(key, query) if provider == "tavily" else source._search_serper(key, query))
            if not isinstance(items, list):
                continue
            for item in items:
                if isinstance(item, dict):
                    url = item.get("url") or item.get("link")
                    if isinstance(url, str) and employer_for_url(url):
                        urls.add(canonicalize_url(url))
            if items:
                break
    results = await asyncio.gather(*(resolve_official_url(u) for u in sorted(urls)[:16]), return_exceptions=True)
    jobs = [j for j in results if isinstance(j, RawJob)]
    logger.info("Official search resolved %s employer-published vacancies", len(jobs))
    return jobs
