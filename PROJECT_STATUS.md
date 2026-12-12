# Placement AI - Project Status

Last Updated: 2026-12-12

## Completed Agents (11 Total)
1. Job Platform Discovery Agent (`agents/platform_discovery_agent.py`)
2. MNC Career Discovery Agent (`agents/mnc_discovery_agent.py`)
3. Job Validity Verification Agent (`agents/verification_agent.py`)
4. Independent Cross-Verification Agent (`agents/cross_verification_agent.py`)
5. Freshness Verification Agent (`agents/freshness_agent.py`)
6. Eligibility Verification Agent (`agents/eligibility_agent.py`)
7. Salary and Company Research Agent (`agents/salary_company_agent.py`)
8. Duplicate Detection Agent (`agents/deduplication_agent.py`)
9. Intelligent Recommendation Agent (`agents/recommendation_agent.py`)
10. Telegram Notification Agent (`agents/telegram_agent.py`)
11. **NEW** LinkedIn Discovery Agent (`agents/linkedin_discovery_agent.py`) - Uses Search API (Tavily/Serper) to discover LinkedIn posts & referral links

## Supported Job Sources
- Greenhouse Public Boards (`greenhouse`): OK
- Lever Public Boards (`lever`): OK
- Ashby Public Boards (`ashby`): OK
- SmartRecruiters Public API (`smartrecruiters`): OK
- Remotive Public API (`remotive`): OK
- Arbeitnow Public API (`arbeitnow`): OK
- LinkedIn Public Job Search (`linkedin_public`): Intermittent
- **NEW** LinkedIn Search API Discovery (`linkedin_search_api`): Active (requires `SEARCH_API_KEY`)
- Direct MNC Career Portals (`mnc_career_source`): OK

## Completed Integrations
- Telegram Bot (`@OffCampusxBot`): Connected & verified
- MongoDB Atlas (`placement_ai`): Connection fixed with Network Access `0.0.0.0/0`
- Google Gemini API: Connected with model fallback & quota handling
- Orchestrator, APScheduler (`Asia/Kolkata`), CLI (`main.py`), GitHub Actions workflow (`.github/workflows/daily_jobs.yml`)

## New Features (since last update)
- **Agent 11 LinkedIn Discovery Agent**: Discovers LinkedIn public posts, hiring posts, and referral links via Search API
- **Strict Fresher Filter**: `MAX_EXPERIENCE_YEARS=0` → only 0 years / < 1 year experience jobs
- **Secret Stripping**: All env secrets auto-stripped of trailing newlines/spaces in GitHub Actions
- **Non-Tech Role Exclusion**: Added `non_tech_excluded_keywords` to filter out Sales/HR/Recruiting roles
- **10/12 Tests Passing**

## Missing Credentials
- `SEARCH_API_KEY` – Add Tavily or Serper key for LinkedIn/Instagram public post discovery

## Test Results
- `pytest tests -v`: **12/12 passed**
- `main.py --test-telegram`: OK (`@OffCampusxBot`)
- `main.py --test-database`: OK (`placement_ai`)
- `main.py --send --run-type evening`: Completed → **4 jobs delivered**

## Current Errors
- None

## Resolved Errors
- Fixed trailing newline bug in `.env` → `InvalidURL` error on GitHub Actions
- MongoDB Atlas Network Access whitelist (`0.0.0.0/0`) added
- Excluded non-technical roles (sales, HR, recruiting, etc.)
- Pre-filter eligibility before verifying candidates

## Local Execution Status
- Fully tested locally with 12/12 tests passing

## Deployment Status
- Deployed to `https://github.com/pintu143-jpg/placement.git`
- Automatic schedule enabled (08:00 AM, 02:00 PM, 07:00 PM IST)
- Next task: **Add `SEARCH_API_KEY` secret** for LinkedIn/Instagram post discovery