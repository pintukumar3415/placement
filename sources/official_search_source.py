"""Discover candidate URLs via search; trust only employer-hosted JobPosting data."""
import asyncio
from urllib.parse import urlsplit, parse_qs

from config.settings import load_companies
from models.job import RawJob
from services.http_client import http_client
from sources.linkedin_search_api_source import LinkedInSearchAPISource, _resolve_provider_chain
from utils.job_page import iter_job_postings, same_identity, enrich_from_posting
from utils.url_utils import canonicalize_url, is_valid_official_apply_url
from utils.logger import get_logger
from bs4 import BeautifulSoup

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
        'site:jobs.lever.co India software engineer intern graduate junior',
        'site:job-boards.greenhouse.io India software engineering intern associate graduate',
        'site:boards.greenhouse.io India software developer fresher graduate intern',
        'site:jobs.smartrecruiters.com India graduate software engineer trainee intern',
        'site:jobs.ashbyhq.com India software engineer intern junior',
        'site:amazon.jobs India software development engineer intern graduate',
    ]
    async def search(provider, key, query):
        return await (source._search_tavily(key, query) if provider == "tavily" else source._search_serper(key, query))

    # One key per provider; a bounded set of queries across both search indexes.
    providers = dict(reversed(chain))
    batches = await asyncio.gather(*(search(provider, key, query) for query in queries
                                     for provider, key in providers.items()), return_exceptions=True)
    urls = set()
    for items in batches:
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict):
                url = item.get("url") or item.get("link")
                if isinstance(url, str) and employer_for_url(url):
                    urls.add(canonicalize_url(url))
    logger.info("Official search found %s trusted employer URL leads", len(urls))
    results = await asyncio.gather(*(resolve_official_url(u) for u in sorted(urls)[:32]), return_exceptions=True)
    jobs = [j for j in results if isinstance(j, RawJob)]
    logger.info("Official search resolved %s employer-published vacancies", len(jobs))
    return jobs


async def resolve_public_linkedin_job(lead: RawJob) -> RawJob | None:
    """Resolve explicit employer URLs from an accessible public job page only.
    Do not sign in, bypass restrictions, or use LinkedIn date as employer date.
    """
    try:
        parsed = urlsplit(lead.source_url)
    except ValueError:
        return None
    if parsed.hostname not in ("www.linkedin.com", "linkedin.com") or not parsed.path.startswith("/jobs/view/"):
        return None
    status, final, html = await http_client.get_text(lead.source_url)
    if status != 200 or not html or urlsplit(final).hostname not in ("www.linkedin.com", "linkedin.com"):
        return None
    soup = BeautifulSoup(html, "lxml")
    urls = []
    for anchor in soup.select("a[href]"):
        href = anchor.get("href", "")
        if not isinstance(href, str):
            continue
        try:
            p = urlsplit(href)
        except ValueError:
            continue
        # Only extract the explicit destination from a public apply link;
        # never follow unrestricted redirect endpoints.
        if p.hostname in ("linkedin.com", "www.linkedin.com") and p.path.startswith("/redir/redirect"):
            href = parse_qs(p.query).get("url", [""])[0]
        if employer_for_url(href) and same_identity(lead.company, employer_for_url(href)):
            urls.append(href)
    for url in list(dict.fromkeys(urls))[:3]:
        job = await resolve_official_url(url)
        if job and same_identity(lead.title, job.title):
            job.raw_metadata["social_sources"] = [lead.source_url]
            return job
    return None
