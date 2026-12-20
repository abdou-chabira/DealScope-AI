# Test report: ssrf-and-outreach-xss

Result: `485 passed, 3 xfailed in 5.54s` (`pytest -q`). `ruff check .` and `ruff format --check .` are clean.
The 3 xfails are older, unrelated strict xfails in `apps/common/tests/test_ai.py` (LLM non-object JSON, null competitors, non-dict outreach items). They are documented DEFECTs owned by backend.

## Coverage mapped to design section 10
| Section 10 item | Tests |
| --- | --- |
| `check_url_syntax` reject/accept lists | `common/tests/test_safe_fetch.py` (backend) |
| `is_public_ip` table | `test_safe_fetch.py` |
| Mixed public/private resolver gives `UnsafeURLError`, no send | `test_safe_fetch.py` |
| Rebinding: one resolve, IP pinned, Host header, `server_hostname` | `test_safe_fetch.py`, `test_safe_fetch_integration.py` (real local TLS server: SNI, cert check, Host) |
| Redirects: private target, relative Location, 4 hops | `test_safe_fetch.py` |
| Size, chunked cap, content type | `test_safe_fetch.py` |
| `trust_env=False`, `allow_redirects=False`, `stream=True` | `test_safe_fetch.py` |
| `fetch_html` never raises; `scrape_company_profile` propagates | `common/tests/test_scraper.py` |
| `find_internal_link` same-site rules | `test_scraper.py` |
| Competitor `website` blanked (10.0.0.1, javascript:, :8080) | `analysis/tests/test_services.py`; **new** pipeline-level: `companies/tests/test_xss_pipeline_e2e.py::test_llm_competitor_pointing_at_metadata_service_is_blanked_and_never_fetched` (169.254.169.254, and `safe_get` never called) |
| Careers link to another host not followed | `test_scraper.py` (unit); **new** collector-level: `test_jobs_collector_does_not_follow_careers_link_to_another_host`, `test_fetch_layer_receives_only_the_company_host_when_page_links_elsewhere` |
| Profile name cleaning; outreach caps and enum coercion | `test_scraper.py`, `test_text.py`, `outreach/tests/test_outreach.py` |
| Ingest rejects internal URLs (7 cases, 400, no `.delay`, nothing stored) | `companies/tests/test_api.py` |
| **New:** exact 400 message text (private address, scheme, credentials, port) | `test_api.py::test_ingest_400_message_*` |
| `last_error` is one of 3 fixed constants for all exception kinds; unsafe not retried | `companies/tests/test_tasks.py`; **new** end to end: `test_last_error_does_not_echo_scraped_or_internal_text_end_to_end` |
| Data migration | `companies/tests/test_scrub_migration.py` |
| **New:** frontend guard (the design's `test_frontend_guard.py`) | `common/tests/test_frontend_guard.py`: scans `templates/**/*.html` and `apps/*/static/**/*.js`. Flags `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `srcdoc`, `eval`, `new Function`, `setAttribute('on...')`, `javascript:`, inline `<script>` bodies (including unclosed or uppercase), `<script>` with neither `src` nor a body, and `on*=` attributes (case-insensitive, handles Django tags inside tags). `application/json` and `ld+json` scripts, HTML and `{# #}` comments, and full-line JS comments are ignored. A sink after code on the same line as a comment is still caught. The detectors have 40+ positive and negative unit cases. |
| **New:** end-to-end XSS | `test_xss_pipeline_e2e.py`: hostile `<title>` goes through ingest, pipeline (AI fallback) and the API JSON (payload as data) and is escaped in the `/` HTML; the name and URL are escaped in attributes; `/` has no inline script body and loads `dashboard.js` |
| CSP on HTML pages, none on API; report-only switch | `test_csp.py` (backend); **new** `test_csp_coverage.py`: `/`, `/accounts/login/`, `/signup/`, `/account/settings/` carry the exact configured policy; no `unsafe-inline` or `unsafe-eval` in `script-src`; JSON 200 and 401 have no CSP; a header set by a view is not overwritten |
| Manual browser QA | **OPEN**, see below |

## Mutation checks (all restored, diffs verified)
- `el.innerHTML = x` appended to `dashboard.js` made the guard fail. An inline `<script>` and an `onclick=` in `index.html` made it fail.
- `_safe_website` bypassed: the competitor SSRF test failed.
- `{{ company.name|safe }}`: both dashboard escaping tests failed.
- `last_error = str(exc)`: the end-to-end test failed.
- `_same_site` check removed: both collector tests failed.
Backups were restored with `cp`, not `git checkout`.

## Not covered, and why
- **Manual browser QA (OPEN, for the orchestrator).** Serve a page titled `<img src=x onerror=alert(1)>` with no LLM key and ingest it. Check that the outreach shows the literal text, with no alert and no CSP violation in the console. Also check the readiness ring and animation, the settings submit button, the `/admin/` login and the Google Fonts loading. JS runtime behaviour (DOM rendering in `dashboard.js`) is not executable in pytest, as decided in D8. The guard only proves that no sinks exist.
- The CSP on `/admin/` and the DRF browsable API is part of the manual QA item.
- Real DNS and real internet are never used. TLS pinning is tested only against loopback servers.
- Ops follow-ups (IMDSv2, egress rules) are outside the repo.

## Defects found in the new code
None. All new tests passed against the implementation on the first run, and the mutation checks showed they can fail.
Notes, not defects:
- The scanner treats a comment as ignorable only when it fills the whole line. Mid-line `/* innerHTML */` would be flagged, which errs toward false positives.
- ~~`healthz` still leaks `str(exc)`~~ — fixed by the backend in this change (added to scope by the orchestrator); covered by `apps/common/tests/test_views.py::test_healthz_does_not_leak_exception_text`.

## Manual browser QA (orchestrator, 2026-12-20)

Chrome against `runserver` (dev settings with a throwaway SQLite DB, enforced CSP):

| Check | Result |
| --- | --- |
| Stored payloads `<img src=x onerror=…>` and `<script>…</script>` in outreach subject/body, rendered via ingest → poll → `renderPersonaOutreach` | Shown as literal text; 0 `<img>` elements in the page; `document.title` unchanged (no handler ran) |
| Readiness ring, count-up, trend badges (`renderLiveReadiness`) | Render as before |
| Only external scripts on `/` and `/account/settings/` | `dashboard.js` / `settings.js` only, no inline script |
| Google Fonts under CSP | Inter and Space Grotesk loaded on both pages |
| Settings key input | No `value` attribute |

Not checked in a browser: `/admin/`, the DRF browsable API, the 429 path, mobile widths.
