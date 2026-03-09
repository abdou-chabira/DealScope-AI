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
- Sales insight generation (pain points, objections, budget tier, buying signals)
- Buyer-readiness scoring (Fit + Intent + Change + Pain weighted score with explainability)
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
│   ├── analysis/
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
		SCRAPE[Website Scraper\nrequests + BeautifulSoup]
		AI[AI Service\nOpenAI Responses API]
		PIPE[Pipeline Orchestrator\nsummary + competitors + insights + outreach]
	end

	subgraph DATA["Data Layer"]
		PG[(PostgreSQL\nUsers, Companies, Insights,\nCompetitors, Outreach)]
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
	CELERY --> SCRAPE
	CELERY --> PIPE
	PIPE --> AI
	AI --> OPENAI
	PIPE --> PG
	API --> PG
	AUTH --> PROFILE
	PROFILE --> PG
	PROFILE -.per-user key.-> AI
```

## Local Run (Docker)

1. `copy .env.example .env`
2. `docker compose up --build`
3. Open http://localhost:8000
4. Create account at `/signup/`
5. Optional: Save your OpenAI key at `/account/settings/`

## Local Run (without Docker)

1. Create venv and activate
2. `pip install -r requirements/dev.txt`
3. `copy .env.example .env`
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
