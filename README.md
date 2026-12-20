# DealScope AI

[![tests](https://github.com/abdou-chabira/DealScope-AI/actions/workflows/tests.yml/badge.svg)](https://github.com/abdou-chabira/DealScope-AI/actions/workflows/tests.yml)

Paste a company URL and get a sales brief: what the company does, who it competes with, how ready it is to buy, and outreach drafts for the CEO, VP Sales and RevOps.

Built with Django, Django REST Framework, Celery, Redis and PostgreSQL. AI runs through OpenAI, with a free OpenAI-compatible provider as fallback.

![Dashboard with three demo companies and their readiness scores](dealscope/docs/dashboard.png)

## How it works

1. `POST /api/companies/ingest/` stores the URL and queues a Celery task, so the request returns at once.
2. The worker scrapes the site and asks the AI for a summary, sales insights and competitors.
3. Signal collectors look for hiring, new technology and funding news. One failing collector never stops the others.
4. The readiness score combines fit (25%), intent (30%), change (30%) and pain (15%), and stores the factors behind it.
5. Celery Beat repeats signals, competitor snapshots and scores every night, which gives the daily and weekly trends.

Without an AI key the pipeline still runs and uses safe default texts.

## Features

- Account creation and login
- Per-account OpenAI API key, encrypted at rest (Fernet) and never sent back to the browser
- Per-user rate limits on the endpoints that trigger scraping and LLM calls
- Per-account OpenAI integration toggle (enable/disable)
- Automatic AI provider fallback (OpenAI -> free OpenAI-compatible provider -> safe defaults)
- Company URL ingestion endpoint
- Website scraping (title/meta/description)
- AI company summary generation
- Competitor detection (5 competitors)
- **Competitor tracking over time** (periodic snapshots + typed change detection: headline/positioning, messaging, pricing, tech stack)
- Sales insight generation (pain points, objections, budget tier, buying signals)
- **Buyer-intent signal ingestion** (pluggable collectors: hiring / careers, tech-stack changes, AI-extracted funding & news) with a company activity feed
- Buyer-readiness scoring (Fit + Intent + Change + Pain weighted score with explainability), now boosted by fresh signals
- Daily buyer-readiness recalculation with `daily_delta` and `weekly_delta`
- Multi-contact personalized outreach generation (CEO, VP Sales, RevOps; cold email + LinkedIn + follow-up)
- REST API with Django REST Framework
- Background processing via Celery + Redis
- Plain HTML dashboard

## Built with an AI Agent Team

New features in DealScope go through a team of specialised [Claude Code](https://claude.com/claude-code)
sub-agents. Each one has a single responsibility, gets only the tools it needs, and hands work
off through written specs instead of chat. A workflow skill coordinates them. The first versions
of the app were written before this setup existed.

**Worked example: [`secure-ai-credentials`](dealscope/docs/specs/secure-ai-credentials/).** This
feature encrypts per-user API keys at rest, stops the settings page from sending the key back to the
browser, rate-limits the endpoints that trigger LLM spend, and replaces three copies of the credential
logic with one resolver. Every handoff is in the folder:

| Step | Artifact | What it shows |
| --- | --- | --- |
| architect | [`design.md`](dealscope/docs/specs/secure-ai-credentials/design.md) | Data model, reversible migration, throttle contract. It also caught a `prod.py` override that would have silently disabled the rate limits. |
| ux-designer | [`ux.md`](dealscope/docs/specs/secure-ai-credentials/ux.md) | Five page states with exact copy, a 429 message that reads `Retry-After`, accessibility checklist |
| test-engineer | [`test-report.md`](dealscope/docs/specs/secure-ai-credentials/test-report.md) | Coverage mapped to the test plan, migration tested both ways, mutation checks |
| security-reviewer | [`security-review.md`](dealscope/docs/specs/secure-ai-credentials/security-review.md) | Verdict, a reproduced race in the throttle counter, hardening items that were fixed |

```mermaid
flowchart LR
    REQ[/build-feature idea/] --> ARCH[architect<br/>design.md + API contract]
    ARCH --> HUMAN{Human<br/>approval}
    HUMAN --> BE[backend-engineer]
    HUMAN --> UX[ux-designer<br/>ux.md]
    UX --> FE[frontend-engineer]
    BE --> FE
    FE --> QA[test-engineer<br/>pytest + test-report.md]
    FE --> SEC[security-reviewer<br/>security-review.md]
    QA -- defects --> FIX[fix loop ≤ 2 rounds]
    SEC -- High/Critical --> FIX
    FIX --> BE & FE
```

| Agent | Model | Tools | Responsibility |
| --- | --- | --- | --- |
| `architect` | Opus | read + write specs | System design, data model, API contract, test plan |
| `backend-engineer` | Sonnet | read, edit, shell | Django/DRF/Celery code that follows the contract |
| `ux-designer` | Sonnet | read + write specs | Flows, every UI state, microcopy, accessibility |
| `frontend-engineer` | Sonnet | read, edit, shell | Templates and vanilla JS, safe by default (XSS/CSRF) |
| `test-engineer` | Sonnet | read, edit, shell | pytest suite: tenant isolation first, no network |
| `security-reviewer` | Opus | read-only + report | Verified, severity-ranked findings (SSRF, LLM injection, authz) |

How the setup applies agentic best practices:

- **Contract-first handoffs**: `design.md` is the single source of truth. Agents report a
  disagreement with it; they don't silently diverge. Each feature leaves an audit trail in
  [`dealscope/docs/specs/`](dealscope/docs/specs/).
- **Least privilege**: designers and the security reviewer can't change app code. Hooks block
  every agent from touching secrets and production config.
- **Models matched to the work**: Opus does reasoning-heavy design and security review; Sonnet
  does implementation.
- **Parallel where independent**: backend and UX run at the same time, then tests and security
  review run at the same time.
- **Human in the loop** at the design gate. The fix loop is capped at 2 rounds and then escalates.
- **Shared knowledge as skills**: project conventions (`django-conventions`, `ui-conventions`,
  `security-checklist`) are loaded into the agents that need them, so instructions aren't
  copied across agent files.
- **Fast feedback**: a post-edit hook catches Python syntax errors as soon as a file is written.
- **Evidence over claims**: agents must paste real `pytest` output, and security findings must
  show the code path from input to impact.

```
.claude/
├── agents/        architect, backend-engineer, ux-designer, frontend-engineer, test-engineer, security-reviewer
├── skills/        build-feature (orchestrator), django-conventions, ui-conventions, security-checklist
├── hooks/         protect-files.py (PreToolUse), check-python.py (PostToolUse)
└── settings.json  permissions allow/deny + hook wiring
CLAUDE.md          project memory: commands, architecture, conventions, workflow
```

Usage: `/build-feature add CSV export of companies with readiness scores`. Or call one agent
directly: *"use the security-reviewer agent to audit the scraper"*.

## Project Structure

```
dealscope/
├── config/
│   ├── settings/
│   │   ├── base.py
│   │   ├── dev.py
│   │   └── prod.py
│   ├── celery.py
│   ├── urls.py
│   └── wsgi.py
├── apps/
│   ├── companies/
│   ├── insights/
│   ├── outreach/
│   ├── analysis/       # competitors + competitor snapshots & change tracking
│   ├── signals/        # buyer-intent signal collectors, models, feed API
│   └── common/
├── requirements/
│   ├── base.txt
│   ├── dev.txt
│   └── prod.txt
├── templates/
│   └── index.html
├── .env.example
├── docker-compose.yml
├── Dockerfile
├── manage.py
└── README.md
```

## Architecture Diagram

```mermaid
flowchart LR
	U[User in Browser]
	UI[Plain HTML Dashboard\nindex.html]
	AUTH[Auth Pages\nlogin / signup / settings]

	subgraph DJ["Django App (DRF + Views)"]
		API[Companies / Insights APIs]
		HOME[Home View]
		PROFILE[UserProfile\nPer-user OpenAI Key]
		TASKQ[Enqueue Pipeline Task]
	end

	subgraph ASYNC["Background Processing"]
		CELERY[Celery Worker]
		BEAT[Celery Beat\nnightly schedules]
		SCRAPE[Website Scraper\nrequests + BeautifulSoup]
		AI[AI Service\nOpenAI Responses API]
		PIPE[Pipeline Orchestrator\nsummary + competitors + insights + outreach]
		SIG[Signal Collectors\njobs + tech + news/funding]
		TRACK[Competitor Tracker\nsnapshot + diff over time]
	end

	subgraph DATA["Data Layer"]
		PG[(PostgreSQL\nUsers, Companies, Insights,\nCompetitors, Snapshots, Signals, Outreach)]
		REDIS[(Redis\nBroker + Result Backend)]
	end

	OPENAI[(OpenAI API)]

	U --> UI
	U --> AUTH
	UI --> HOME
	AUTH --> DJ
	UI --> API
	API --> TASKQ
	TASKQ --> REDIS
	REDIS --> CELERY
	BEAT --> REDIS
	CELERY --> SCRAPE
	CELERY --> PIPE
	CELERY --> SIG
	CELERY --> TRACK
	PIPE --> SIG
	PIPE --> TRACK
	SIG --> SCRAPE
	SIG --> AI
	TRACK --> SCRAPE
	TRACK --> AI
	SIG -.boosts intent & change.-> PIPE
	AI --> OPENAI
	PIPE --> PG
	SIG --> PG
	TRACK --> PG
	API --> PG
	AUTH --> PROFILE
	PROFILE --> PG
	PROFILE -.per-user key.-> AI
```

## Contributing

`main` is protected: changes land only through pull requests with passing CI (tests, ruff lint and format, migration check). After cloning, enable the local guards once:

```bash
git config core.hooksPath .githooks   # refuses commits on main and pushes to main
```

Then work on a branch (`git switch -c feat/<topic>`), push it and open a PR using the template.

## Run locally

You need Python 3.12+ and Redis. The development settings use SQLite, so no database setup is needed.

```bash
cd dealscope
python -m venv .venv && source .venv/bin/activate
pip install -r requirements/dev.txt

export DJANGO_SETTINGS_MODULE=config.settings.dev
export CELERY_BROKER_URL=redis://localhost:6379/0
export CELERY_RESULT_BACKEND=redis://localhost:6379/1

python manage.py migrate
python manage.py runserver
```

In a second terminal with the same environment, start the worker: `celery -A config worker -P prefork -l info`.
For the nightly jobs, also run `celery -A config beat -l info`.

Then open http://localhost:8000/signup/. You can add your own OpenAI key at `/account/settings/`.

## Run with Docker

`docker-compose.yml` starts the web app, worker, scheduler and Redis. It has no database service: copy `.env.example` to `.env` inside `dealscope/`, point `DB_*` (or `DATABASE_URL`) to a PostgreSQL server and set `DJANGO_SETTINGS_MODULE=config.settings.prod`. See [DEPLOY-AWS.md](dealscope/DEPLOY-AWS.md) for a full deployment.

## Tests

```bash
cd dealscope && pytest
```

The tests cover scoring, signal collection, competitor change detection, scraping helpers, the AI fallback chain and API access rules, including tenant isolation on every endpoint. They run on `config.settings.test` (in-memory SQLite and Celery broker) and never touch the network.

Tests live next to the code in `dealscope/apps/<app>/tests/`. Known defects are kept as `xfail(strict=True)` tests until they are fixed, so a fix makes CI flag the test for clean-up. CI also runs `ruff check` and `ruff format --check`.

## Key API Endpoints

- `POST /api/companies/ingest/` with `{ "url": "https://example.com" }`
- `GET /api/companies/`
- `GET /api/companies/{id}/`
- `POST /api/companies/{id}/reprocess/`
- `GET /api/companies/{id}/competitors/`
- `GET /api/companies/{id}/competitor-changes/` — timeline of detected competitor changes
- `POST /api/companies/{id}/competitors/track/` — trigger on-demand competitor tracking
- `GET /api/competitors/{competitor_id}/snapshots/` — historical snapshots for one competitor
- `GET /api/signals/` — cross-company buyer-intent signal feed (filter with `?source=` / `?kind=`)
- `GET /api/companies/{id}/signals/` — signals for one company
- `POST /api/companies/{id}/signals/collect/` — trigger on-demand signal collection
- `GET /api/companies/{id}/insight/`
- `GET /api/companies/{id}/outreach/`
- `GET /api/companies/{id}/outreach/?persona=ceo|vp_sales|revops`
- `GET /api/insights/`
- `GET /api/readiness/`
- `GET /api/readiness/?min_score=60&readiness_band=warm`
- `GET /api/companies/?min_readiness=70&ordering=-readiness`
- `GET /api/companies/{id}/readiness/`

The readiness payload includes:

- `daily_delta`: difference vs latest prior daily snapshot
- `daily_trend_label`: `up` | `down` | `flat` | `unknown`
- `weekly_delta`: difference vs score snapshot from at least 7 days earlier
- `weekly_trend_label`: `up` | `down` | `flat` | `unknown`

The `factors.signals` object now also reports how recent buyer-intent signals contributed:

- `intent_boost` / `change_boost`: points added to the intent and change dimensions
- `recent_count`: signals counted within the scoring window
- `window_days`: how far back signals still count (default 30)
- `counts_by_kind`: signal counts grouped by kind

## Buyer-Intent Signals

Signals are time-stamped events that indicate a company is moving (and therefore more likely to buy). They are collected periodically and on ingest, then feed the buyer-readiness score so that *fresh movement* — not just static profile data — drives the intent and change dimensions.

Collectors (in `apps/signals/collectors.py`), all running on the free stack (scraping + the configured AI fallback):

- **JobPostingsCollector** — locates a careers page and detects active GTM/engineering hiring (`hiring` signal).
- **TechChangeCollector** — diffs the current detected tech stack against the stored profile (`tech_adoption` signal).
- **NewsFundingCollector** — uses the AI service to extract explicit signals (funding, expansion, leadership, product launches) from page text.

Signal kinds map to readiness dimensions: `hiring`, `funding`, `expansion`, `product_launch` boost **intent**; `leadership`, `tech_adoption`, `other` boost **change**. Boosts are weighted, summed over the recent window, and capped per dimension. Signals are deduped per company by a `(source, kind, title)` fingerprint.

Add a new source by subclassing `BaseSignalCollector` and registering it in `DEFAULT_COLLECTORS`.

## Competitor Tracking Over Time

Beyond one-time detection, each competitor with a known website is snapshotted periodically. Consecutive snapshots are diffed to produce typed `CompetitorChange` records:

- `headline` — positioning / H1 or title change
- `messaging` — meta-description change (AI-summarized into one sentence)
- `pricing` — pricing-page content change
- `tech` — newly adopted technologies
- `first_seen` — baseline recorded the first time a competitor is tracked

Snapshots capture headline, meta description, a pricing-page text summary, tech stack, and a content hash used to skip unchanged sites.

## Scheduled Jobs (Celery Beat)

| Task | Schedule (UTC) | Purpose |
| --- | --- | --- |
| `apps.signals.tasks.collect_signals_for_all_companies` | 01:00 daily | Collect fresh buyer-intent signals |
| `apps.analysis.tasks.track_all_competitor_changes` | 01:30 daily | Snapshot competitors and record changes |
| `apps.insights.tasks.recalculate_buyer_readiness_scores_daily` | 02:00 daily | Recompute readiness (incl. signal boosts) |

Auth pages:

- `GET /accounts/login/`
- `GET /signup/`
- `GET /account/settings/`

## Deployment Notes

- Web + worker can deploy to Render.
- Redis can use Render Redis free tier.
- PostgreSQL can use Neon free tier by setting `DB_*` env vars.
- You can set a global fallback `OPENAI_API_KEY` in environment variables.
- Each account can override with their own key in `/account/settings/`.
- Each account can also disable OpenAI entirely from `/account/settings/`; when disabled, requests skip OpenAI and use fallback provider/default outputs.
- If no OpenAI key is available, the app can use a free OpenAI-compatible provider by setting:
  - `FALLBACK_AI_API_KEY`
  - `FALLBACK_AI_MODEL` (default: `llama-3.3-70b-versatile`)
  - `FALLBACK_AI_BASE_URL` (default: `https://api.groq.com/openai/v1`)
