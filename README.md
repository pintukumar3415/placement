# Placement AI – Autonomous Multi-Agent Job Recommendation System

Placement AI is an autonomous 10-agent Python system that discovers, verifies, ranks, and delivers top off-campus fresher & zero mandatory years of experience tech job opportunities directly to Telegram (`@OffCampusxBot`).

## Architecture (10 Agents)
1. **Job Platform Discovery Agent**: Concurrently queries Greenhouse, Lever, Ashby, SmartRecruiters, Remotive, Arbeitnow, and LinkedIn public feeds.
2. **MNC Career Discovery Agent**: Monitors official MNC career APIs (e.g., Amazon Jobs, NVIDIA Workday, and configured ATS boards).
3. **Job Validity Verification Agent**: Verifies active status, official apply URLs, deadlines, and rejects closed/fraudulent listings.
4. **Independent Cross-Verification Agent**: Follows redirects and cross-checks employer identity and role presence.
5. **Freshness Verification Agent**: Prioritizes jobs posted within 72 hours, with a verified 7-day fallback and rejects unknown posting dates.
6. **Eligibility Verification Agent**: Filters for MCA/BCA, zero mandatory years of experience, and extracts matched/missing skills.
7. **Salary & Company Research Agent**: Extracts official CTC/stipend in LPA or uses verified cache; displays `Not Disclosed` when unsupported.
8. **Duplicate Detection Agent**: Prevents duplicates via SHA-256 content hash, canonical URL, company+job ID, and MongoDB Atlas history.
9. **Intelligent Recommendation Agent**: Scores 0–100 (Skills 30, Education 25, Experience 20, Freshness 15, Reputation 10) and selects top 3–4 jobs.
10. **Telegram Notification Agent**: Sends formatted cards with inline `Apply Now` buttons and atomic daily cap enforcement (max 12/day).

## Local Usage
```powershell
.\.venv\Scripts\python.exe main.py --test-telegram
.\.venv\Scripts\python.exe main.py --test-database
.\.venv\Scripts\python.exe main.py --test-sources
.\.venv\Scripts\python.exe main.py --dry-run
.\.venv\Scripts\python.exe main.py --discover
.\.venv\Scripts\python.exe main.py --send
.\.venv\Scripts\python.exe main.py --schedule
```

## Cloud Deployment Notes (GitHub Actions)
- Configured in `.github/workflows/daily_jobs.yml` for `02:30 UTC` (08:00 IST), `08:30 UTC` (14:00 IST), and `13:30 UTC` (19:00 IST).
- GitHub Actions cron schedules may experience 5–20 minute queue delays on free-tier runners.
- Scheduled runs are enabled on the default branch. Before sending, the workflow runs regression tests and checks MongoDB and Telegram channel access. GitHub schedules can be delayed substantially; the trigger schedule determines the run type, not the runner clock.


## Operational audit
- Keep all credentials in GitHub Actions repository secrets, never in tracked files. See `.env.example` for names.
- Required for production: `MONGODB_URI`, `TELEGRAM_BOT_TOKEN`, and either `TELEGRAM_CHANNEL_ID` or `TELEGRAM_CHAT_ID`. Search provider and Gemini keys are optional but improve discovery and summaries.
- Use GitHub Actions → Placement AI Daily Jobs → Run workflow → dry_run=true to run without sending messages. A dry run does not write notification history.
- LinkedIn and optional Instagram search are discovery leads only. An exact independently discovered official apply URL is required before they supply corroboration. Instagram is off by default; set repository variable `ENABLE_INSTAGRAM_DISCOVERY=true` to enable the rate-limited searches. No social account credentials needed.
- Greenhouse update dates are not original posting dates; vacancies with no verified posting date are excluded.
- Job match is a heuristic, not an employer ATS score or guarantee of eligibility. Workday pages and other JS-only/blocked pages may be excluded by strict live verification.
- Run `python -m pytest -q` for the offline regression suite; live credential tests cannot be replaced by mock tests.
- Delivery is at most four jobs per run and twelve per day, not a guaranteed quota. Source health, verified posting dates (72-hour priority, 7-day maximum), employer eligibility, and duplicate checks take precedence.


## Delivery reliability enhancement
- New direct employer-search resolver uses existing Tavily/Serper keys and verifies employer host/ATS tenant, matching JobPosting metadata, original date, location and full description. It also resolves official links found in LinkedIn/optional Instagram leads.
- Each shortlisted job is rechecked on its current employer page before sending. Permanent duplicate checks run before the verification cap, and alternate eligible candidates can fill gaps.
- Telegram messages are length-bounded, HTML-escaped, and include a direct Apply Now button, eligibility details, evidence and clearly labelled heuristic profile score. Unknown salary or qualifications are not invented.
- Telegram rate limits retry only definite rate-limit responses. A network timeout can mean a sent message whose response was lost, so an uncertain delivery reservation is preserved for manual reconciliation rather than posting duplicate messages.
- GitHub Actions now runs regression tests and a non-notifying pipeline dry-run on relevant main-branch pushes. A manually selected `test_message` sends exactly one clearly labelled message to the existing configured chat and logs its message ID; it does not consume the job notification quota.
- Test actual Telegram acceptance locally with `python main.py --test-telegram-delivery` (requires existing bot token and chat ID). A message ID confirms Telegram accepted the send, not that the recipient opened it.
- The enhancement deployment commit requests one explicit smoke message; subsequent ordinary pushes do not send test messages.
- The system intentionally rejects uncertain or unverified jobs. It is not guaranteed to find 3–4 fresh, eligible openings every run. All live credentials remain in existing GitHub secrets.

### Company monitoring

The registry covers 151 unique employers, including Citi and an expanded list
of banking, financial technology, insurance and global capability centres.
Citi receives a dedicated search on every run. Three rotating groups of
career hosts are queried each run to bound search API usage. Individual ATS
integrations and employer-hosted JobPosting verification remain separate:
registry membership does not guarantee an accessible API or a current vacancy.
