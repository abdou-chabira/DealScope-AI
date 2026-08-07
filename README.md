# DealScope AI - MVP

AI Deal Intelligence & Competitor Tracker for Sales Teams.

## Features Implemented (MVP)

- Account creation and login
- Per-account OpenAI API key settings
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
│   ├── organizations/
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

![DealScope Architecture](docs/diagram.png)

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

## Local Run (Docker)

1. `cp .env.example .env`
2. `docker compose up --build`
3. Open http://localhost:7090 (Compose maps host `7090` → container `8000`)
4. Create account at `/signup/`
5. Optional: Save your OpenAI key at `/account/settings/`

## Local Run (without Docker)

1. Create venv and activate
2. `pip install -r requirements/dev.txt`
3. `cp .env.example .env`
4. `set DJANGO_SETTINGS_MODULE=config.settings.dev`
5. `python manage.py migrate`
6. `python manage.py runserver`
7. In another terminal: `celery -A config worker -l info`
8. In another terminal: `celery -A config beat -l info`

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
