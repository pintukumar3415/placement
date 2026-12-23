from typing import Tuple
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

# Domains/paths that represent generic job search pages or unverified aggregators
REJECTED_GENERIC_PATTERNS = [
    "linkedin.com/jobs/search",
    "linkedin.com/jobs/view",  # discovery only, must resolve to official apply link unless company-specific
    "naukri.com/jobs-in-",
    "naukri.com/software-developer-jobs",
    "google.com/search",
    "indeed.com/jobs",
    "in.indeed.com/jobs",
    "glassdoor.co.in/Job",
    "glassdoor.com/Job",
    "freshersworld.com/jobs",
]

OFFICIAL_ATS_DOMAINS = [
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "jobs.lever.co",
    "jobs.ashbyhq.com",
    "myworkdayjobs.com",
    "jobs.smartrecruiters.com",
    "careers.smartrecruiters.com",
    "oraclecloud.com",
    "successfactors.com",
    "successfactors.eu",
    "eightfold.ai",
    "icims.com",
    "taleo.net",
    "bamboohr.com",
    "recruitee.com",
    "workable.com",
]

GENERIC_CAREER_HOME_PATHS = {"", "/", "/careers", "/careers/", "/jobs", "/jobs/", "/en/careers", "/in-en/careers"}

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "ref", "referer", "gh_src", "source", "fbclid", "gclid", "trk", "trackingId",
}


def canonicalize_url(url: str) -> str:
    if not url:
        return ""
    url = url.strip()
    try:
        parsed = urlparse(url)
    except ValueError:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    query_params = parse_qs(parsed.query, keep_blank_values=False)
    cleaned_params = {
        k: v for k, v in query_params.items() if k.lower() not in TRACKING_PARAMS
    }
    sorted_query = urlencode(sorted(cleaned_params.items()), doseq=True)
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((
        parsed.scheme.lower(),
        parsed.netloc.lower(),
        path,
        "",
        sorted_query,
        "",
    ))


def is_official_ats_domain(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == domain or host.endswith("." + domain) for domain in OFFICIAL_ATS_DOMAINS)


def is_valid_official_apply_url(url: str, company_name: str = "") -> Tuple[bool, str]:
    """
    Validates whether a URL is a direct official application link rather than
    a generic search page, aggregator listing, or generic career homepage.
    """
    if not url or not url.startswith(("http://", "https://")):
        return False, "Missing or invalid HTTP(S) URL"

    lower_url = url.lower()
    for pat in REJECTED_GENERIC_PATTERNS:
        if pat in lower_url:
            return False, f"Generic or aggregator URL rejected: {pat}"

    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return False, "Malformed URL"
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host or parsed.username or parsed.password or port not in (None, 443):
        return False, "Unsafe application URL"
    path = parsed.path.lower()

    # Reject generic career homepages without a specific job ID or path
    if path in GENERIC_CAREER_HOME_PATHS and not parsed.query:
        return False, "Generic company career homepage rejected (no specific vacancy)"

    # Official ATS platforms with specific job path
    if is_official_ats_domain(url):
        parts = [p for p in path.split("/") if p]
        from config.settings import load_companies
        family_by_host = {"boards.greenhouse.io": "greenhouse", "job-boards.greenhouse.io": "greenhouse",
                          "jobs.lever.co": "lever", "jobs.ashbyhq.com": "ashby", "jobs.smartrecruiters.com": "smartrecruiters"}
        family = family_by_host.get(host)
        if family and parts:
            boards = load_companies().get("public_ats_boards", {}).get(family, [])
            known_slugs = {b["slug"].lower() for b in boards if b["company"].casefold() == company_name.casefold()}
            if known_slugs and parts[0] not in known_slugs:
                return False, "ATS tenant does not match configured employer"
            if family == "greenhouse" and not (len(parts) >= 3 and parts[1] == "jobs" and parts[2].isdigit()):
                return False, "Not a specific Greenhouse listing"
            if family in ("lever", "ashby", "smartrecruiters") and len(parts) < 2:
                return False, "Not a specific ATS listing"

        if parts and parts[-1] in {"jobs", "careers", "search", "openings", "positions"} and not parsed.query:
            return False, "Generic ATS vacancy list"
        if len(parts) >= 2 or "gh_jid=" in lower_url or "jobid=" in lower_url.replace("_", ""):
            return True, "Verified official ATS vacancy URL"
        if "ashbyhq.com" in parsed.netloc.lower() and len(path.strip("/").split("/")) >= 2:
            return True, "Verified Ashby vacancy URL"
        if "lever.co" in parsed.netloc.lower() and len(path.strip("/").split("/")) >= 2:
            return True, "Verified Lever vacancy URL"
        if "greenhouse.io" in parsed.netloc.lower() and ("/jobs/" in path or "gh_jid" in lower_url):
            return True, "Verified Greenhouse vacancy URL"
        if "myworkdayjobs.com" in parsed.netloc.lower() and "/job/" in path:
            return True, "Verified Workday vacancy URL"
        if "smartrecruiters.com" in parsed.netloc.lower() and len(path.strip("/").split("/")) >= 2:
            return True, "Verified SmartRecruiters vacancy URL"

    # Company-owned domain must match the configured career host or curated company name.
    from config.settings import load_companies
    entries = [c for group in load_companies().get("categories", {}).values() for c in group]
    known = next((c for c in entries if c["name"].casefold() == company_name.casefold()), None)
    if known:
        career_host = (urlparse(known.get("career_url", "")).hostname or "").lower()
        # Allow subdomains of the configured host, not arbitrary substring matches.
        if career_host and (host == career_host or host.endswith("." + career_host)) and any(x in path for x in ("/job/", "/jobs/", "/position/", "/vacancy/", "/opening/", "/apply", "/job-details/", "/job-offer/", "/vacancies/")) and path.rstrip("/") != urlparse(known.get("career_url", "")).path.rstrip("/"):
            return True, "Configured employer career URL"
    # Unknown company domains need independent ownership evidence; do not infer from a URL path.
    return False, "Employer domain not in trusted company registry"

