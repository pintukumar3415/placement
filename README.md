# Placement AI

**An automated, multi-agent job discovery and recommendation system for students, fresh graduates and early-career technology job seekers.**

Placement AI searches public job sources and official employer career portals, filters opportunities against a candidate's profile, verifies application links, ranks suitable vacancies and delivers actionable recommendations directly to Telegram. Instead of repeatedly checking career websites, students can spend more time preparing for interviews, improving their skills and applying to relevant positions.

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Placement AI Daily Jobs](https://github.com/pintukumar3415/placement/actions/workflows/daily_jobs.yml/badge.svg)](https://github.com/pintukumar3415/placement/actions/workflows/daily_jobs.yml)
[![Telegram](https://img.shields.io/badge/Telegram-Notifications-229ED9?logo=telegram&logoColor=white)](https://telegram.org/)

## Table of contents

- [Why Placement AI?](#why-placement-ai)
- [Who can benefit?](#who-can-benefit)
- [How it works](#how-it-works)
- [Multi-agent architecture](#multi-agent-architecture)
- [Job coverage and selection](#job-coverage-and-selection)
- [Telegram recommendations](#telegram-recommendations)
- [Automated schedule](#automated-schedule)
- [Technology stack](#technology-stack)
- [Getting started](#getting-started)
- [GitHub Actions deployment](#github-actions-deployment)
- [Testing and troubleshooting](#testing-and-troubleshooting)
- [Project structure](#project-structure)
- [Limitations and responsible use](#limitations-and-responsible-use)

## Why Placement AI?

Finding an off-campus opportunity often involves switching between multiple job portals, identifying outdated or duplicate listings, understanding eligibility requirements and locating genuine application pages. Placement AI automates much of this research and prioritization, while leaving the application decision to the candidate.

| Challenge | How Placement AI helps |
| --- | --- |
| Spending hours searching multiple websites | Collects job leads from multiple configured public sources and employer search queries. |
| Missing newly posted opportunities | Prioritizes jobs published in the last 72 hours and searches up to seven days as a fallback. |
| Finding roles that accept freshers | Checks mandatory experience, degree requirements, role relevance and location. |
| Fake, expired or misleading job links | Checks official domains, vacancy pages, deadlines and suspicious recruitment signals. |
| Repeated job notifications | Uses MongoDB history, canonical URLs and job identifiers to reduce duplicates. |
| Unclear job requirements | Highlights required, matched and missing skills to guide preparation. |
| Difficulty deciding what to apply for first | Ranks eligible opportunities using an explainable profile-match score. |
| Constantly checking for updates | Delivers selected jobs through Telegram on a scheduled basis. |

## Who can benefit?

- **College students:** Discover technical internships, graduate programmes and relevant off-campus openings, while checking whether the employer accepts current students.
- **MCA, BCA and other relevant degree holders:** Find roles aligned with their education and technical skills.
- **Fresh graduates:** Prioritize entry-level openings that do not require previous full-time professional experience.
- **Early-career job seekers:** Customize the candidate profile and experience settings for their needs.
- **Career changers:** Use matched and missing skills as a starting point for learning and tailoring applications.

The supplied profile is oriented toward an India-based MCA/BCA fresher with software engineering, full-stack development, AI/ML and data skills. It is configurable, not a universal eligibility guarantee.

## How it works

```mermaid
flowchart TD
    A[GitHub Actions schedule or manual run] --> B[Job discovery]
    B --> C[Official career portals and ATS feeds]
    B --> D[Search APIs and public social leads]
    C --> E[Normalize and resolve employer links]
    D --> E
    E --> F[Deduplicate and check notification history]
    F --> G[Freshness and eligibility filters]
    G --> H[Live vacancy verification and cross-check]
    H --> I[Salary and company information]
    I --> J[Profile scoring and ranking]
    J --> K[Final live link and eligibility recheck]
    K --> L{Eligible verified jobs?}
    L -- Yes --> M[Telegram alert with Apply Now]
    M --> N[MongoDB notification history]
    L -- No --> O[No job alert; record run outcome]
```

1. A scheduled or manual run starts the orchestrator.
2. Discovery agents collect job leads from supported employer portals, ATS feeds and search APIs. LinkedIn and optional Instagram leads are not treated as verified vacancies on their own.
3. The pipeline normalizes links, removes duplicates, checks dates and evaluates relevant fresher eligibility.
4. Verification agents check the direct employer page, vacancy status, deadline and identity. Employer metadata is used when available.
5. Matching jobs receive salary/company information and an explainable recommendation score.
6. Shortlisted jobs are rechecked shortly before delivery. The Telegram agent sends only eligible verified selections, subject to notification limits.
7. MongoDB stores delivery history and run statistics. Candidates review the job description and apply themselves.

## Multi-agent architecture

The system includes 12 dedicated agent modules (10 core agents plus LinkedIn and optional Instagram discovery agents), coordinated by [`orchestrator.py`](orchestrator.py).

| Agent | Responsibility |
| --- | --- |
| Platform Discovery | Collects leads from configured public job sources and ATS boards. |
| MNC Career Discovery | Fetches opportunities from supported direct employer career feeds. |
| LinkedIn Discovery | Searches publicly accessible LinkedIn job and hiring-post leads. |
| Instagram Discovery | Optional search-based public hiring-post discovery; disabled by default. |
| Job Validity Verification | Checks official apply URLs, closed/expired signals, deadlines and possible scams. |
| Independent Cross-Verification | Rechecks the live destination and matching employer/role details. |
| Freshness Verification | Evaluates the original posting date and recent-job priority. |
| Eligibility Verification | Checks technical role, degree, experience and India/worldwide location suitability; extracts skills. |
| Salary and Company Research | Extracts supported salary information and company context. |
| Duplicate Detection | Removes duplicate listings and checks prior notifications in MongoDB. |
| Intelligent Recommendation | Assigns a weighted profile score and ranks eligible jobs. Gemini can enrich summaries. |
| Telegram Notification | Formats alerts, adds application buttons, handles delivery limits and generates daily reports. |

The [official employer search resolver](sources/official_search_source.py) supplements the discovery agents with dedicated and rotating employer queries. Not every module calls an LLM; deterministic checks enforce the core filters.

## Job coverage and selection

### Company coverage

The current [company registry](config/companies.json) contains **151 unique employers**, spanning:

| Category | Companies |
| --- | ---: |
| Global product-based companies | 34 |
| Indian product companies and startups | 22 |
| Banking, FinTech and financial services | 51 |
| IT services and consulting | 24 |
| Global capability centres | 5 |
| Additional ATS-only employers | 15 |
| **Total unique employers** | **151** |

Examples include Google, Microsoft, Amazon, Cisco, Qualcomm, Adobe, Salesforce, Citi, JPMorgan Chase, Goldman Sachs, Bank of America, State Street, NatWest, Standard Chartered, LSEG, Razorpay, PhonePe, Infosys, TCS, OpenAI and Databricks.

Citi receives a dedicated search every run. Three rotating groups of employer career hosts are searched each run to control API usage. The registry also contains 35 configured public ATS board entries across Greenhouse, Lever, Ashby and SmartRecruiters. Registry membership does **not** mean each employer has a dedicated or accessible live API.

### Target roles

- Software Engineer / SDE / Associate Software Engineer
- Full Stack, Frontend and Backend Developer
- Java, Python, JavaScript and other relevant development roles
- AI/ML, Generative AI and Agentic AI Engineer
- Data Analyst, Data Engineer and related technical roles
- Technical internships and graduate technology programmes

### Default filters

| Rule | Default |
| --- | --- |
| Location | India or clearly worldwide-eligible roles |
| Posting date | Last 72 hours prioritized; seven-day maximum |
| Experience | Zero mandatory years; ranges such as 0–2 years accepted when freshers are eligible |
| Qualification | MCA/BCA or potentially compatible relevant qualifications; confirm employer criteria |
| Minimum profile-match score | 65/100 (75+ prioritized within freshness priority) |
| Application link | Direct official employer/recognized ATS vacancy link |
| Unknown posting date, expired and unpaid roles | Excluded under default configured filters |
| Delivery | Up to four selected jobs per run, up to 12 job alerts per day |

### Recommendation score

| Factor | Maximum points |
| --- | ---: |
| Technical skill compatibility | 30 |
| Educational eligibility | 25 |
| Experience compatibility | 20 |
| Freshness | 15 |
| Company reputation | 10 |
| **Total** | **100** |

This is a **heuristic profile-match score**, not an employer's ATS evaluation, selection probability or job guarantee. Missing skills are guidance for preparation, not an instruction to claim skills not possessed.

## Telegram recommendations

Each delivered job includes key information to help the recipient decide whether to apply.

**Illustrative format only — this is not an actual vacancy:**

> 🚀 TOP JOB RECOMMENDATION #01
>
> 🏢 Example Company
>
> 💼 Associate Software Engineer  
> 📍 Bengaluru, India | Onsite / Hybrid  
> 💰 Salary: Not Disclosed  
> 🎓 Qualification: Relevant degree; confirm eligibility  
> 📅 Batch: Not specified — check official eligibility  
> 👨‍💻 Experience: 0–2 years (minimum 0)  
> 🕒 Posted: 72-hour priority  
> ⏳ Deadline: Not disclosed  
> 🎯 Profile Match: 85/100 (illustrative heuristic score)  
> 🛠 Skills: Python, SQL, Git  
> ✅ Matched: Python, Git  
> ⚠️ Improve / review: SQL  
> 🛡 Verification: Employer page and cross-check  
> 🔗 **Apply Now** (direct official vacancy link in a real alert)

Real alerts additionally include the role summary, recommendation reason, source and salary evidence when available. The evening report summarizes discoveries, verified jobs, recommendations and other run statistics.

The configured bot is [@OffCampusxBot](https://t.me/OffCampusxBot). Opening the bot does not automatically subscribe a user to alerts: delivery goes to the configured Telegram chat/channel. To use your own destination, configure your bot and chat/channel ID.

## Automated schedule

GitHub Actions runs the pipeline three times per day:

| Run | India time (IST) | UTC | Purpose |
| --- | --- | --- | --- |
| Morning | 08:00 AM | 02:30 | Discover and send eligible jobs |
| Afternoon | 02:00 PM | 08:30 | Discover and send eligible jobs |
| Evening | 07:00 PM | 13:30 | Discover eligible jobs and send daily report |

The scheduled workflow runs in the cloud, so a personal computer does not need to remain powered on. Actual start times may be delayed by GitHub Actions scheduling and availability. If there are no qualifying jobs, the system does not invent recommendations to fill the quota.

## Technology stack

| Component | Technology |
| --- | --- |
| Programming language | Python 3.12 |
| Orchestration | Asyncio, modular multi-agent pipeline |
| AI assistance | Google Gemini API (optional) |
| Web discovery | Tavily and Serper search APIs; public ATS feeds |
| HTTP and extraction | HTTPX, Requests, Beautiful Soup, lxml |
| Database | MongoDB Atlas / PyMongo |
| Messaging | Telegram Bot API / python-telegram-bot |
| Configuration and models | Pydantic, environment variables, JSON |
| Scheduling | GitHub Actions, APScheduler for local execution |
| Testing | Pytest, pytest-asyncio |

## Getting started

### 1. Clone and install dependencies

Requires Python 3.12 and Git. For Windows PowerShell:

```powershell
git clone https://github.com/pintukumar3415/placement.git
cd placement
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

For Linux/macOS:

```bash
git clone https://github.com/pintukumar3415/placement.git
cd placement
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

### 2. Configure credentials

Edit your local `.env` using [`.env.example`](.env.example) as a template.

| Variable | Purpose |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | Bot token obtained from [BotFather](https://t.me/BotFather). Required for delivery. |
| `TELEGRAM_CHAT_ID` | Destination chat ID, if no channel is configured. |
| `TELEGRAM_CHANNEL_ID` | Destination channel ID; takes precedence over chat ID. Grant bot permission to post. |
| `MONGODB_URI` | MongoDB connection string. Required for live duplicate-safe delivery. |
| `MONGODB_DB_NAME` | Database name; defaults to `placement_ai`. |
| `GEMINI_API_KEY` | Optional Gemini API key for enriched recommendations. |
| `GEMINI_MODEL` | Gemini model; use a model available to your key. |
| `SEARCH_API_KEY_TAVILY` | Tavily API key for search-based discovery. |
| `SEARCH_API_KEY_SERPER` | Serper API key; additional coverage/failover. |
| `SEARCH_API_KEY`, `SEARCH_API_PROVIDER` | Optional general key/provider pair (`tavily` or `serper`). |
| `ENABLE_INSTAGRAM_DISCOVERY` | Optional public Instagram search discovery; defaults to `false`. |

Gemini and search keys are optional for basic public-feed discovery but improve search coverage or explanations. Keep credentials private; do not commit `.env`, share tokens in messages or publish API keys.

### 3. Personalize your job search

- [`config/candidate_profile.json`](config/candidate_profile.json): education, skills, experience and preferences.
- [`config/job_roles.json`](config/job_roles.json): role keywords and excluded titles.
- [`config/companies.json`](config/companies.json): employer career URLs, ATS boards and employer search priority.
- [`config/sources.json`](config/sources.json): source configuration.
- [`.env.example`](.env.example): defaults and selection limits. Copy into your private `.env` and adjust as needed. The GitHub workflow explicitly sets zero mandatory years of experience.

Only include actual qualifications and skills in your profile.

### 4. Test and run locally

On Windows, replace `python` below with `.\.venv\Scripts\python.exe` if the virtual environment is not activated.

```bash
python -m pytest -q
python main.py --test-database
python main.py --test-telegram
python main.py --test-gemini
python main.py --test-search
python main.py --test-sources
python main.py --dry-run
```

After reviewing a successful dry run:

```bash
python main.py --test-telegram-delivery
python main.py --send --run-type manual
```

The first command sends one clearly labelled test message, not a job alert. The second command may send real verified job recommendations. For a local continuously running scheduler, use `python main.py --schedule`. Avoid running the local scheduler alongside the same cloud schedule unnecessarily.

## GitHub Actions deployment

1. Fork the repository or use your own copy with Actions enabled.
2. Open **Settings → Secrets and variables → Actions → New repository secret**.
3. Add the required MongoDB and Telegram credentials plus any optional AI/search keys listed above. The supplied workflow also supports existing GitHub secrets named `TAVILY_API_KEY` and `SERPER_API_KEY`; no duplicate secrets are required.
4. Open **Actions → Placement AI Daily Jobs → Run workflow**.
5. Select `dry_run=true` and `test_message=false` to test the pipeline without sending alerts.
6. To test Telegram delivery, set `test_message=true`. This sends one explicit test notification and runs discovery without sending real job alerts.
7. To send real recommendations manually, set `dry_run=false` and `test_message=false`. Scheduled runs send automatically when eligible jobs exist.

Workflow configuration: [`.github/workflows/daily_jobs.yml`](.github/workflows/daily_jobs.yml).

Relevant normal pushes run tests and a dry-run pipeline. Documentation-only edits do not trigger that workflow. GitHub scheduling, provider quotas and channel permissions must remain operational for delivery.

## Testing and troubleshooting

Run the offline regression suite with:

```bash
python -m pytest -q
```

Run logs are available in the [GitHub Actions dashboard](https://github.com/pintukumar3415/placement/actions). The suite covers date parsing, eligibility, link checks, source handling, ranking, deduplication, notification formatting, simulated delivery failures and company registry behavior. Offline tests do not replace live connectivity checks.

| Symptom | What to check |
| --- | --- |
| No jobs received | Check verified and eligible counts in the latest action log; zero qualifying vacancies is a valid result. |
| Search API not configured | Check repository secret names and run `--test-search`. |
| Telegram connection failed | Check token, target chat/channel and posting permissions. |
| MongoDB connection failed | Check connection URI, database user and network access. Live sending is blocked to protect against duplicates if persistent storage is unavailable. |
| Gemini unavailable | Check key/model/quota; core ranking can continue without Gemini. |
| Duplicate or uncertain delivery | Inspect delivery history and logs. Uncertain sends are held for manual reconciliation rather than blindly retried. |

A Telegram message ID confirms that Telegram accepted a send; it does not prove the user opened or read the notification.

## Project structure

```text
placement/
├── agents/                     # Discovery, verification, ranking, notification
├── config/                     # Candidate profile, companies, sources, settings
├── models/                     # Job and recommendation data models
├── services/                   # Database, Gemini and HTTP services
├── sources/                    # Job platform and employer adapters
├── utils/                      # Date, URL, text and metadata utilities
├── tests/                      # Offline regression tests
├── .github/workflows/          # Cloud automation
├── .env.example                # Configuration template (no real secrets)
├── main.py                     # Command-line entry point
├── orchestrator.py             # Multi-agent pipeline
├── scheduler.py                # Local scheduling
├── requirements.txt
└── README.md
```

## Limitations and responsible use

- Placement AI is a recommendation tool, not a recruitment agency or an automatic job-application service.
- Students must confirm their degree, graduation batch, experience requirements, deadline and other employer criteria before applying.
- Source access, posting data and search provider quotas can change. Some job pages are blocked, JavaScript-only or missing trustworthy publication dates and are excluded.
- Search results and public social posts are discovery leads, not proof of authenticity or freshness; the pipeline requires official vacancy evidence. Verification reduces risk but cannot eliminate it.
- Salary is displayed as not disclosed when unsupported; estimates, if available, are labelled and are not offers.
- Delivery counts are maximums, not a guaranteed daily minimum. Prefer no alert over a stale, unsuitable or unverified listing.
- Respect source access policies. Do not bypass login requirements, rate limits or restrictions, or enter confidential information on untrusted pages.

## Contributing

Suggestions for additional official company career sources, better eligibility checks, accessibility and robust verification are welcome through [GitHub Issues](https://github.com/pintukumar3415/placement/issues). Include source evidence and add regression tests for code changes. Never include private credentials.

## Author

**Pintu Kumar** — MCA student, NIT Karnataka, Surathkal.

Built to make off-campus job discovery more efficient and actionable for students and job seekers.

[GitHub profile](https://github.com/pintukumar3415)
