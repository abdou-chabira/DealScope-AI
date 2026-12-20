# Security review: secure-ai-credentials  (2026-12-20, commit 6fe228c + uncommitted changes on `chore/credibility-cleanup`)
Verdict: PASS WITH FIXES

Scope: `apps/common/{crypto.py,models.py,forms.py,views.py,services/credentials.py,migrations/0003_encrypt_openai_api_key.py}`,
`config/settings/{base,dev,test,prod}.py`, the four throttled views, the three resolver call sites,
`templates/account/settings.html`, and the 429 handling in `templates/index.html`. I reviewed against the threat model
in `design.md` §8. The unrelated cleanup on the branch introduces no security issue that I could find in the files above.

How I verified: I read the code paths and ran a throwaway probe suite in the scratchpad, with no app code changed. The
probe used the Django test client under `config.settings.test` and imported `config.settings.prod` and
`config.settings.dev` in subprocesses with controlled env vars. Results are quoted below where they matter.

No Critical, High or Medium findings. One Low finding.

## Findings

### [LOW] Throttle counter is a non-atomic read-modify-write, so concurrent bursts exceed the per-user limit
- Location: the throttle is applied at `apps/companies/views.py:16-17` (ingest), `apps/companies/views.py:80-81`
  (reprocess), `apps/signals/views.py:50-51` (collect) and `apps/analysis/views.py:64-65` (track). The race is in DRF
  `SimpleRateThrottle.allow_request` / `throttle_success` (DRF 3.18.3): `history = cache.get(key)`, then
  `cache.set(key, history + [now])`.
- Issue: two requests from the same user that both read `history` before either writes it are both allowed, and only
  one timestamp is kept (a lost update). Moving to a shared Redis cache fixes the per-worker multiplication the design
  worried about, but the check itself is still not atomic across the 3 gunicorn workers x 2 threads.
- Evidence: the probe forced 6 `ScopedRateThrottle` checks to interleave (all reads before any write), with
  `ai_pipeline` at `2/hour`. Result: `allowed=6 recorded_history_len=1`. All 6 requests passed and the counter recorded 1.
- Exploit scenario: an authenticated tenant scripts parallel `POST /api/companies/ingest/` bursts with different URLs.
  Each burst that lands inside the GET->SET window counts as roughly one request. The real window is about one Redis
  round trip, so the gain is a small multiple of the configured rate (bounded by worker concurrency), not unlimited.
  Impact is extra scraping and LLM spend on the platform key. Low, because unthrottled signup already allows the
  larger Sybil bypass (see "Known, out of scope").
- Fix: use an atomic fixed-window counter in Redis for these scopes. For example, add this to `apps/common/throttling.py`
  and use it in place of `ScopedRateThrottle` on the 4 views:
  ```python
  from django.core.cache import cache
  from rest_framework.throttling import ScopedRateThrottle


  class AtomicScopedRateThrottle(ScopedRateThrottle):
      """Fixed-window counter using atomic INCR; safe across workers."""

      def allow_request(self, request, view):
          self.scope = getattr(view, self.scope_attr, None)
          if not self.scope:
              return True
          self.rate = self.get_rate()
          self.num_requests, self.duration = self.parse_rate(self.rate)
          self.key = self.get_cache_key(request, view)
          window = int(self.timer() // self.duration)
          key = f"{self.key}:{window}"
          cache.add(key, 0, self.duration)  # SET NX EX
          self.count = cache.incr(key)  # atomic INCR
          self.window_end = (window + 1) * self.duration
          return self.count <= self.num_requests

      def wait(self):
          return max(0, self.window_end - self.timer())
  ```
  Add a test: N threads behind a barrier allow exactly `rate` requests. An outer `limit_req` in nginx on `/api/` is
  also a cheap extra layer.
- Owner: backend

## Hardening suggestions (not blocking)

1. **Mark the key as a sensitive POST parameter and sensitive variable.** Add
   `@sensitive_post_parameters("openai_api_key")` to `account_settings` (`apps/common/views.py:63-65`) and
   `@sensitive_variables("raw", "new_api_key")` to `UserProfile.set_openai_api_key` and `update_ai_settings`. Today a
   500 on that POST under `dev.py` (`DEBUG=True`) shows the raw key in the technical error page's POST and frame-locals
   sections. The same would happen in prod as soon as `ADMINS` / `AdminEmailHandler` or an error tracker such as Sentry
   is added. I found no prod path that logs it today, because the prod `LOGGING` console formatter prints only the
   message, so this is not a finding.
2. **Plaintext keys outlive the migration.** `RemoveField` in `0003` drops the column, but RDS snapshots and backups
   taken before the deploy still hold plaintext keys, and Postgres dead tuples and WAL keep them until vacuum and
   rotation. Add a deploy step: expire or restrict pre-migration snapshots, and tell affected users to rotate their
   OpenAI keys if any of those backups may have leaked. The **reverse migration** writes plaintext back into
   `openai_api_key` (`0003:13-17`). This is acceptable: it restores the exact pre-feature state, it is an explicit
   operator action, it fails closed on an undecryptable row (`SecretDecryptionError` propagates and the transaction
   rolls back on Postgres), and it cannot truncate (new keys are validated to 255 characters or fewer). Put a warning
   comment on `decrypt_existing_keys` saying a rollback puts keys back in plaintext.
3. **Make the dev key derivation unreachable from workers.** `dev.py:12-16` derives the Fernet key from `SECRET_KEY`,
   whose base default is the public string `"change-me"`. That is fine for dev only, and I confirmed it stays out of
   prod: `prod.py` imports `base`, not `dev`, and refuses to boot without valid keys. Without `FIELD_ENCRYPTION_KEYS` it
   raises `RuntimeError ... must be set`, and with a malformed key it raises `RuntimeError ... malformed Fernet key`,
   with no key material in the message or its cause. However, `config/celery.py:5` and `manage.py:7` default
   `DJANGO_SETTINGS_MODULE` to `config.settings.dev`. The Dockerfile `ENV` and the compose files override that, but a
   worker started outside Docker without the variable would run with `DEBUG=True` and the derived key. It would then
   silently fail to decrypt every user's key and bill the platform key instead. Default `celery.py` to
   `config.settings.prod`, or fail if the variable is unset. Optionally use HKDF with a `b"dealscope-field-encryption"`
   info label in place of a bare `sha256(SECRET_KEY)`, for key separation.
4. **Deploy config is incomplete (fail-closed, but it will break throttled endpoints).** Design §11 step 6 is not done.
   `render.yaml` has no `FIELD_ENCRYPTION_KEYS` / `CACHE_URL` placeholders, and its two workers declare no env vars at
   all. `.env.production.example` mentions neither variable. `docker-compose.prod.yml` has no `redis` service (it
   expects ElastiCache), yet `prod.py:65` defaults `CACHE_URL` to `redis://redis:6379/2`. If an operator forgets
   `CACHE_URL`, all four throttled endpoints return 500. I verified that Redis being down gives a **500 with no task
   enqueued**, which is fail-closed and matches design §9. Add the placeholders, and consider returning 503 for
   cache-connection errors on these views.
5. **Dependency floor.** `requirements/base.txt` pins `cryptography>=44,<52`. That allows 44.0.0, which is affected by
   CVE-2024-12797 (bundled OpenSSL in the wheels; fixed in 44.0.1). The vulnerable code is not reachable here (the app
   does no TLS with raw public keys), but scanners will flag it. Bump the floor to `>=44.0.1`. (`pip-audit` and `bandit`
   are not installed, so I did not run them.)
6. **Provider error logging (pre-existing).** `apps/common/services/ai.py:37` logs `str(exc)` from the OpenAI SDK.
   `AuthenticationError` messages mask the key (`sk-...****abcd`), so nothing leaks today. Logging
   `type(exc).__name__` plus the status code would remove the dependence on the SDK's masking.
7. Throttles also count `GET`/`OPTIONS`/405 requests to the four POST-only views, because DRF checks throttles in
   `initial()` before dispatching to a handler. A user can only use up their own quota this way, so this is noted for
   completeness only.

## Checked and OK

**Encryption**
- `crypto.py`: authenticated `MultiFernet` (first key encrypts, any key decrypts). `decrypt_secret` maps both
  `InvalidToken` and non-ASCII tokens (`UnicodeError`) to `SecretDecryptionError` with a fixed message, and
  `from None` drops the cause chain. Nothing is logged.
- `lru_cache(maxsize=1)` on `_cipher()`: it builds the cipher once per process from settings. It does not cache
  exceptions, so an empty key list raises `ImproperlyConfigured` every time and never yields a usable cipher. Rotating
  keys needs a restart of web and workers, as documented in design §4.3. Tests clear the cache where they change keys.
- `test.py` uses a hard-coded test-only key and never reads the env. Prod validates every key with `Fernet(k)` at
  import.
- Migration forward encrypts with the live helper. If keys are missing, it raises before writing anything.

**Key exposure**
- Settings page, every state (probe, client-rendered):
  - A: no key, nothing to leak.
  - B: hint `…WXYZ` only. The full key and its middle are absent from the HTML.
  - C: warning shown, no hint.
  - D: invalid key (whitespace, more than 255 characters, wrong prefix) gives 200, nothing is echoed, and the error
    text is static (`max_length` errors include only the length).
  - Key plus remove: the error is non-field and nothing is echoed.
  - The `<input type="password">` is hand-written with **no `value` attribute** (`settings.html:165`), and the form
    widget uses `render_value=False`.
- Flash messages are fixed strings (`credentials.py:45-51`). The DB holds only a Fernet token, and the probe asserted
  that the key is not in the stored column.
- No serializer references `UserProfile` or the key. `apps/common/admin.py` does not exist, so `UserProfile` is not in
  the admin.
- Celery tasks receive only `company.id` (`views.py` `.delay(...)` sites). The key is decrypted only in the resolver,
  and only when the integration is enabled.
- The resolver warning logs only `owner.pk` (`credentials.py:31`).
- All three call sites use `resolve_ai_credentials(company.owner)`, and the old helpers are removed
  (`companies/services.py:47`, `analysis/services.py:163`, `signals/collectors.py:137`).

**Throttling**
- DRF order is authenticate, then permissions, then throttle (`views.py` `initial()`). Unauthenticated callers get 403
  before the throttle, so the IP-based `get_ident` fallback (and `X-Forwarded-For` spoofing) is never reached.
- Cache key is `throttle_<scope>_<user.pk>`, so scopes are independent and users are independent.
- A cross-tenant id is counted and then returns 404 from `get_object_or_404(..., owner=request.user)`. It cannot reach
  another tenant's row.
- The `prod.py` `REST_FRAMEWORK` merge keeps `DEFAULT_THROTTLE_RATES` and removes the Browsable API (verified by
  import). Prod is always on Redis (shared). `test.py` uses LocMem.
- No other endpoint enqueues pipeline, signal or competitor work, or calls the LLM synchronously: insights and outreach
  views are read-only list and retrieve views.

**Settings view**
- `@login_required` + `@never_cache`. Verified header:
  `Cache-Control: max-age=0, no-cache, no-store, must-revalidate, private`.
- CSRF: `CsrfViewMiddleware` is active, there is no `csrf_exempt` anywhere, and a POST without a token returns 403
  (probe).
- The redirect is to the named route `account-settings`. `?next=https://evil.example` is ignored
  (`Location: /account/settings/`), so there is no open redirect.
- Tenant scoping is only through `get_or_create(user=request.user)`, with no id from the client, so there is no IDOR.

**index.html 429 handling**
- All new output uses `textContent` (`setStatus`, and `resultEl.textContent = JSON.stringify(...)` at lines
  845/855). `className` is set only from literal strings. No new `innerHTML`, `insertAdjacentHTML` or `href` sinks were
  added.
- `Retry-After` is parsed with `parseInt(..., 10)`, guarded by `Number.isFinite(s) && s > 0`, and only ever turned into
  a minutes/hours string. There is no automatic retry loop.
- `credentials: 'same-origin'` and `X-CSRFToken` are kept.

## Known, out of scope (already tracked; not made worse by this change)
- **SSRF** in `apps/common/services/scraper.py` (`requests.get` on user URLs, link following in collectors).
- **Stored XSS** via `innerHTML` in `renderPersonaOutreach` (`templates/index.html`). The new 429 code does not touch
  it.
- **No login/signup brute-force protection.** Related point: unthrottled signup lets one person create many accounts,
  and each new account gets fresh `ai_pipeline` / `ai_refresh` quotas. The per-user limits are only as strong as the
  cost of creating an account. Also, `REST_FRAMEWORK` sets no `DEFAULT_AUTHENTICATION_CLASSES`, so DRF's default
  `BasicAuthentication` is enabled on `/api/`. That gives a second, CSRF-free place to guess passwords, and it should be
  handled in the same brute-force follow-up (restrict to `SessionAuthentication`).

## Resolution (fix round 1, backend-engineer)
- Fixed: `@sensitive_post_parameters("openai_api_key")` on the settings view and `@sensitive_variables` on
  `update_ai_settings` (test: `test_posted_key_is_redacted_in_error_reports_when_view_raises`).
- Fixed: `cryptography>=44.0.1,<52` (excludes the CVE-2024-12797 release).
- Fixed: `_try_json_completion` logs only the exception type.
- Fixed: warning comment on the plaintext-writing reverse migration.
- Deferred, tracked as follow-ups: atomic Redis throttle (LOW race), `DJANGO_SETTINGS_MODULE` defaults in
  `celery.py` / `manage.py`, HKDF for the dev key, adding `FIELD_ENCRYPTION_KEYS` / `CACHE_URL` / a `redis` service to
  the production config (human-owned files), and login/signup/BasicAuth brute-force protection.
