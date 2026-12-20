---
name: security-checklist
description: DealScope-specific security checklist — tenant isolation, SSRF in the scraper, LLM prompt injection, XSS of AI/scraped content, secrets and per-user API keys, CSRF, rate limiting, Celery and deployment settings. Use when writing or reviewing DealScope code for security.
user-invocable: false
---

# DealScope security checklist

Threat model: authenticated users are **mutually untrusted tenants**; any website DealScope
scrapes is **attacker-controlled**; LLM output is **untrusted**.

## 1. Authorization / tenant isolation (OWASP A01)
- [ ] Every API view has `IsAuthenticated`.
- [ ] Every queryset/object lookup is scoped to `owner=request.user` (or `company__owner`).
- [ ] IDs in request bodies (e.g. `competitor_id`) are re-checked for ownership, not just URL IDs.
- [ ] Celery tasks triggered by a user can only touch that user's rows.
- [ ] Admin is not exposed without strong auth in prod.

## 2. SSRF — user-supplied URLs (OWASP A10)
Known hotspot: `apps/common/services/scraper.py` calls `requests.get(url)` on user input, and
collectors follow links (careers/pricing pages).
- [ ] Scheme allow-list: `http`/`https` only.
- [ ] Resolve the hostname and reject private, loopback, link-local and metadata ranges
      (`10/8`, `172.16/12`, `192.168/16`, `127/8`, `169.254/16` incl. `169.254.169.254`, `::1`,
      `fc00::/7`), **after** DNS resolution and on every redirect hop (`allow_redirects=False`
      + manual follow, or a validating transport).
- [ ] Timeouts set; response size capped (stream + limit), content-type checked.

## 3. LLM prompt injection & output handling (OWASP LLM01/LLM02)
- [ ] Scraped text is delimited and labelled as untrusted data in prompts; system instructions
      are not concatenated with it.
- [ ] Output is parsed as JSON, validated (types, lengths, enums) and defaulted on failure.
- [ ] LLM output is never executed, used in `eval`, raw SQL, `order_by`, URLs fetched by the
      server, or rendered as HTML.
- [ ] Input size is truncated to bound cost; costly endpoints are rate-limited (DRF throttles).

## 4. XSS (OWASP A03)
- [ ] No `|safe`, `mark_safe`, or `{% autoescape off %}` on user/scraped/AI content.
- [ ] JS uses `textContent`/element creation, never `innerHTML` with API data.
- [ ] Links from data are scheme-checked (`javascript:` blocked) and use `rel="noopener noreferrer"`.

## 5. Injection
- [ ] No raw SQL with string formatting; no `extra()`; `order_by`/`filter` args whitelisted.
- [ ] No `subprocess`/`os.system` with user input; no `pickle` of untrusted data.

## 6. Secrets & sensitive data (OWASP A02)
- [ ] Per-user `openai_api_key` (`apps/common/models.py`) — never returned by any serializer,
      never logged, masked in the settings form; consider encryption at rest.
- [ ] No secrets in code/fixtures; `SECRET_KEY` has no usable default in prod.
- [ ] Logs don't include API keys, full prompts with PII, or session data.

## 7. Session, CSRF, auth (OWASP A07)
- [ ] `CsrfViewMiddleware` active; no `@csrf_exempt` on session-authenticated endpoints.
- [ ] Prod: `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_SSL_REDIRECT`, HSTS,
      `SECURE_PROXY_SSL_HEADER` behind nginx, `CSRF_TRUSTED_ORIGINS`.
- [ ] Login/signup are rate-limited or protected against brute force; password validators on.

## 8. Config & dependencies (OWASP A05/A06)
- [ ] `DEBUG=False` in prod; `ALLOWED_HOSTS` explicit.
- [ ] BrowsableAPIRenderer disabled in prod (optional hardening).
- [ ] Redis/Celery not exposed publicly; Docker runs as non-root.
- [ ] Dependencies pinned to ranges with no known CVEs (`pip-audit`).
