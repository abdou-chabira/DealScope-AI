# DealScope AI — Project Guide for Claude

AI deal-intelligence & competitor tracker for sales teams. Django 5 + DRF + Celery/Redis,
server-rendered templates with vanilla JS, OpenAI (with an OpenAI-compatible fallback provider).

All application code lives in `dealscope/`. Run commands from there.

## Commands

| Task | Command (from `dealscope/`) |
| --- | --- |
| Install dev deps | `pip install -r requirements/dev.txt` |
| Run tests | `pytest` (uses `config.settings.test`: in-memory SQLite, in-memory Celery broker) |
| Lint / format | `ruff check . && ruff format --check .` (fix: `ruff check --fix . && ruff format .`) |
| One app's tests | `pytest apps/companies` |
| Django checks | `python manage.py check` |
| Missing migrations? | `python manage.py makemigrations --check --dry-run` |
| Run locally | `docker compose up --build` → http://localhost:7090 |

## Architecture in one paragraph

`apps/companies` owns `Company` and the ingest pipeline (`services.run_company_pipeline`), which
scrapes a site (`apps/common/services/scraper.py`), calls the LLM (`apps/common/services/ai.py`),
and fans out into `analysis` (competitors + change tracking), `insights` (sales insight +
buyer-readiness score), `signals` (buyer-intent collectors) and `outreach` (persona messages).
Heavy work runs in Celery tasks (`apps/*/tasks.py`); views enqueue and return `202`.
The UI is `templates/index.html` (one page, design tokens in `:root`, `fetch()` against `/api/`).

## Non-negotiable conventions

- **Tenant isolation**: every queryset that returns user data filters by `owner=request.user`
  (directly or via `company__owner`). Use `get_object_or_404(Model, pk=..., owner=request.user)`.
- **Thin views, fat services**: views validate (serializer) → call `services.py` → respond.
  Business logic, LLM calls and DB writes live in `services.py`; async wrappers live in `tasks.py`.
- **Tasks take IDs, not objects**, are idempotent, and never trust that the row still exists.
- **LLM output is untrusted input**: parse to JSON, validate shape, fall back to safe defaults
  (see `_json_completion` in `ai.py`). Never render LLM/scraped text with `|safe` or `innerHTML`.
- **No network in tests**: mock `requests`, the OpenAI client and `.delay()`.
- Never read or edit `.env`, `.env.production` or `docker-compose.prod.yml`.

## Commits & PRs

- **`main` is protected.** Never commit on, merge into or push to `main`. Work on a
  `<type>/<topic>` branch (`git switch -c feat/csv-export`; use `--no-track` when branching from
  `origin/main` so `git push` can't target main), push it, and open a pull request. CI must pass
  before merging. This is enforced by a GitHub ruleset, `.githooks/` (run
  `git config core.hooksPath .githooks` once per clone) and `.claude/hooks/guard-main.py`.

- [Conventional Commits](https://www.conventionalcommits.org/): `feat(signals): add funding collector`,
  `fix(scraper): block private IPs`, `test(insights): cover weekly delta`, `chore: …`, `docs: …`.
- Imperative mood, ≤72-char subject, body explains *why*. One logical change per commit —
  squash "wip"/"fix typo" commits before pushing. Never repeat the same subject twice.
- Every PR fills in `.github/pull_request_template.md` and links its spec folder if it has one.
- Lint before committing: `ruff check . && ruff format --check .` (CI enforces both).

## Agentic workflow

This repo is built with a team of specialised sub-agents (`.claude/agents/`) coordinated by the
`/build-feature` skill. Every feature leaves an audit trail in `dealscope/docs/specs/<feature>/`.

```
/build-feature "<idea>"
  1. architect          → design.md   (system design + API contract)   ── human approves
  2. ux-designer        → ux.md       (flows, states, copy, a11y)      ┐ in parallel
  3. backend-engineer   → models / services / views / migrations       ┘
  4. frontend-engineer  → templates + JS against the API contract
  5. test-engineer      → pytest suite + test-report.md                ┐ in parallel
  6. security-reviewer  → security-review.md (read-only)               ┘
  7. fix loop: failing tests / High+ findings go back to the owning engineer (max 2 rounds)
```

Agents hand off through files, not chat: the design doc is the contract every later agent
reads. If an agent disagrees with the contract it reports back — it does not silently diverge.
