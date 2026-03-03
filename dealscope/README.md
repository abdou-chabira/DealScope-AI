# DealScope AI - MVP

AI Deal Intelligence & Competitor Tracker for Sales Teams.

## Features Implemented (MVP)

- Account creation and login
- Per-account OpenAI API key settings
- Company URL ingestion endpoint
- Website scraping (title/meta/description)
- AI company summary generation
- Competitor detection (5 competitors)
- Sales insight generation (pain points, objections, budget tier, buying signals)
- Personalized outreach generation (cold email, LinkedIn, follow-up)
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

## Local Run (Docker)

1. `copy .env.example .env`
2. `docker compose up --build`
3. Open http://localhost:8000
4. Create account at `/signup/`
5. Save your OpenAI key at `/account/settings/`

## Local Run (without Docker)

1. Create venv and activate
2. `pip install -r requirements/dev.txt`
3. `copy .env.example .env`
4. `set DJANGO_SETTINGS_MODULE=config.settings.dev`
5. `python manage.py migrate`
6. `python manage.py runserver`
7. In another terminal: `celery -A config worker -l info`

## Key API Endpoints

- `POST /api/companies/ingest/` with `{ "url": "https://example.com" }`
- `GET /api/companies/`
- `GET /api/companies/{id}/`
- `POST /api/companies/{id}/reprocess/`
- `GET /api/companies/{id}/competitors/`
- `GET /api/companies/{id}/insight/`
- `GET /api/companies/{id}/outreach/`
- `GET /api/insights/`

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
