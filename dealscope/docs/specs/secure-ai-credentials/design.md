# Secure AI credentials & spend throttling — Design

- **Slug:** `secure-ai-credentials` · **Status:** Approved · **Date:** 2026-12-20
- **Owner agents:** architect → backend-engineer, ux-designer, frontend-engineer, test-engineer, security-reviewer

## 1. Problem & goal
Users can save a personal OpenAI key, but (a) it is stored in plaintext (`UserProfile.openai_api_key`),
(b) `OpenAIKeyForm` uses `PasswordInput(render_value=True)`, so the key goes back to the browser in the HTML
on every visit, (c) three copies of the "which key / is OpenAI allowed" logic can drift, and (d) nothing limits
how often a user can start scraping and LLM work.
**Done when:** the DB holds only ciphertext; no settings response contains the key (only a 4-char hint);
one resolver is used everywhere; the four costly endpoints return `429` once over a configurable per-user rate,
and the limit is shared across gunicorn workers.

**Non-goals (follow-ups):** SSRF hardening of the scraper; XSS in `templates/index.html`; signup/login brute-force
protection; checking a key against OpenAI on save; a key-rotation management command (§4.3).

**Assumptions / open questions:**
- [ ] Who puts `FIELD_ENCRYPTION_KEYS` into `.env.production` / `docker-compose.prod.yml` / Render (web **and** both
      workers)? Agents may not edit those files, so a human must do it before deploy. Prod refuses to boot without it.
- [ ] Are the default rates right? `ai_pipeline` 10/hour and `ai_refresh` 30/hour per user.

## 2. Existing code touched
| Path | Why / what is reused |
| --- | --- |
| `apps/common/models.py` | `UserProfile`: replace `openai_api_key` with an encrypted column + accessors |
| `apps/common/forms.py` | `OpenAIKeyForm` (ModelForm) is replaced by `AccountSettingsForm` (plain `Form`) |
| `apps/common/views.py` | `account_settings`: add `@never_cache`, calls the new service, flash messages, key-state context |
| `templates/account/settings.html` | renders the states in §5.1 plus `messages` |
| `apps/common/services/ai.py` | unchanged. `_openai_client(api_key, allow_openai)` still falls back to `settings.OPENAI_API_KEY` when the key is empty |
| `apps/companies/services.py` | delete `_resolve_openai_api_key_for_company` and `_is_openai_enabled_for_company` (l.46–61) |
| `apps/analysis/services.py` | delete `_resolve_ai_credentials` (l.177); `track_company_competitors` uses the shared resolver |
| `apps/signals/collectors.py` | delete `_resolve_ai_credentials` (l.168); `NewsFundingCollector.collect` uses the shared resolver |
| `apps/companies/views.py`, `apps/signals/views.py`, `apps/analysis/views.py` | add throttling to 4 POST views |
| `config/settings/{base,dev,test,prod}.py` | encryption keys, `CACHES`, throttle rates |
| `requirements/base.txt` | add `cryptography>=43,<46` |

## 3. Key decisions
| Decision | Options considered | Choice & rationale |
| --- | --- | --- |
| How to encrypt | (A) custom model field that encrypts/decrypts on its own; (B) a plain `TextField` of ciphertext plus explicit `set_/get_` methods on the model | **B.** You can see where decryption happens, which makes it easy to review. The migration uses its own field, so it never runs custom field code. No hidden decrypt on every `.save()` or `values()` call. |
| Cipher / key handling | (A) `Fernet` with one key; (B) `MultiFernet` over a comma-separated key list | **B.** Same cipher (AES-128-CBC + HMAC, authenticated). Supports key rotation from day one: the first key encrypts, any key decrypts. |
| Masked hint source | (A) store `last4` in its own column; (B) decrypt on render and take the last 4 chars | **B.** No extra column. A decrypt costs microseconds. A failed decrypt gives its own `unreadable` UI state. |
| Resolver shape | (A) two functions (key, enabled) as today; (B) one function returning a `NamedTuple` | **B.** Callers already unpack `api_key, allow_openai = ...`. One code path, so the two values cannot disagree. |
| Throttle class | (A) DRF `ScopedRateThrottle` + `throttle_scope`; (B) custom `UserRateThrottle` subclasses | **A.** Built in, keyed per user id + scope, rates set in settings. |
| Throttle store | (A) `LocMemCache` (per process); (B) Redis cache | **B** in prod. LocMem would multiply the limit by the number of workers. LocMem in test only. |

## 4. Data model
```python
# apps/common/models.py
class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")   # unchanged
    openai_integration_enabled = models.BooleanField(default=True)                        # unchanged
    openai_api_key_encrypted = models.TextField(blank=True, default="")   # Fernet token, ~440 chars max; "" = no key
    # openai_api_key CharField(255) is REMOVED
    ...
    @property
    def has_openai_api_key(self) -> bool: return bool(self.openai_api_key_encrypted)
    def set_openai_api_key(self, raw: str) -> None:   # "" clears; else encrypt_secret(raw.strip()). Does not save.
    def get_openai_api_key(self) -> str:              # "" if none; raises SecretDecryptionError if unreadable
```
### 4.1 Crypto helper — new `apps/common/crypto.py`
```python
class SecretDecryptionError(Exception): ...
def encrypt_secret(plaintext: str) -> str      # MultiFernet(keys).encrypt(...).decode("ascii")
def decrypt_secret(token: str) -> str          # wraps cryptography.fernet.InvalidToken -> SecretDecryptionError
```
Keys come from `settings.FIELD_ENCRYPTION_KEYS: list[str]` (each a `Fernet.generate_key()` value). The `MultiFernet`
is built lazily and cached with `functools.lru_cache`. Tests that change the setting call `cache_clear()`. If the list
is empty when the helper is used, it raises `ImproperlyConfigured("FIELD_ENCRYPTION_KEYS is not set")`. No
plaintext or ciphertext is ever logged.

| Env | `FIELD_ENCRYPTION_KEYS` env var missing |
| --- | --- |
| prod (`prod.py`) | `RuntimeError` at import, same pattern as `DJANGO_SECRET_KEY`. Each key is also checked with `Fernet(k)`, and a malformed key fails boot. Web **and** Celery workers need it. |
| dev (`dev.py`) | Derive one key: `urlsafe_b64encode(sha256(SECRET_KEY).digest())`. If `SECRET_KEY` changes later, saved keys become `unreadable` (§5.1 state C). |
| test (`test.py`) | Hard-coded constant test key (a valid Fernet key literal), never read from the env. |

`base.py`: `FIELD_ENCRYPTION_KEYS = [k.strip() for k in os.getenv("FIELD_ENCRYPTION_KEYS", "").split(",") if k.strip()]`.

### 4.2 Migration `apps/common/migrations/0003_encrypt_openai_api_key.py` (reversible)
1. `AddField openai_api_key_encrypted` (TextField, blank, default "").
2. `RunPython(forward, backward)` over historical `UserProfile` rows where `openai_api_key != ""`:
   forward sets `openai_api_key_encrypted = encrypt_secret(openai_api_key.strip())`; backward sets
   `openai_api_key = decrypt_secret(openai_api_key_encrypted)`. Use `.iterator()` and `save(update_fields=[...])`.
   If backward fails to decrypt, raise, and the migration aborts (atomic on Postgres).
3. `RemoveField openai_api_key`. Django reverses the steps in reverse order: re-add the column, decrypt into it, drop the new column.

No backfill beyond step 2. Keys longer than 255 chars cannot exist today, so the reverse migration cannot truncate.

### 4.3 Key rotation (brief)
Put the new key first: `FIELD_ENCRYPTION_KEYS=new,old`, then restart web and workers. New writes use `new`, and old
rows still decrypt with `old`. Once a follow-up `manage.py rotate_encryption_keys` has re-encrypted every row
(`MultiFernet.rotate`), remove `old`.

## 5. Settings page & API contract
### 5.1 `GET|POST /account/settings/` (name `account-settings`, server-rendered, `@login_required`, `@never_cache`)
**Form `AccountSettingsForm(forms.Form)`** in `apps/common/forms.py`:
| Field | Type | Rules |
| --- | --- | --- |
| `openai_integration_enabled` | `BooleanField(required=False)` | initial = profile value |
| `openai_api_key` | `CharField(required=False, max_length=255, strip=True)`, `PasswordInput(render_value=False, attrs={"autocomplete": "off", "placeholder": "sk-..."})` | if non-empty: must start with `sk-`, 20–255 chars, no whitespace. Error: **"That doesn't look like an OpenAI key. Keys start with "sk-" and contain no spaces."** |
| `remove_openai_api_key` | `BooleanField(required=False)` | rendered only when a key is saved (states B and C) |
`clean()`: a new key **and** remove ticked together give the non-field error **"Enter a new key or remove the saved one, not both."**

**Template context** (always present): `form`, `key_state` ∈ {`"none"`, `"saved"`, `"unreadable"`},
`key_hint` (`"…abcd"` when `saved`, else `""`), `integration_enabled` (bool, persisted value).
`key_hint` = `"…" + key[-4:]`, computed in the view from `profile.get_openai_api_key()`.

| State | When | Server renders |
| --- | --- | --- |
| A. No key | `not has_openai_api_key` | empty key input; no remove checkbox; no hint |
| B. Key saved | decrypt OK | empty key input; hint `"Key saved, ending in …abcd"`; remove checkbox "Remove saved key"; key helper text says leaving it blank keeps the current key. If `integration_enabled` is false, also: "Your key is kept but not used while the integration is off." |
| C. Key unreadable | `SecretDecryptionError` | empty key input; warning "A key is saved but can't be read. Enter it again or remove it."; remove checkbox |
| D. Validation error | POST invalid → **200**, no DB write | field/non-field errors; key input **empty** (submitted value is never echoed); checkboxes show the submitted values; `key_state`/`key_hint` reflect the **persisted** profile |
| E. Saved | POST valid → **302** to `account-settings` (PRG) | then state A/B with one flash from `django.contrib.messages`: "API key saved." (new key) · "API key removed." (remove) · "Settings saved." (toggle only) |

**POST semantics** (service `update_ai_settings`, §5.2): toggle is always written; non-empty key → replace;
blank key + remove unchecked → **keep current key**; remove checked → clear. Single `save(update_fields=...)`.
The page must not contain the plaintext key in any state (key input has no `value` attribute).

### 5.2 Shared services — new `apps/common/services/credentials.py`
```python
class AICredentials(NamedTuple):
    api_key: str
    allow_openai: bool


def resolve_ai_credentials(owner: "AbstractBaseUser | None") -> AICredentials: ...
def update_ai_settings(profile: UserProfile, *, enabled: bool, new_api_key: str, remove_api_key: bool) -> str:
    """Persist; returns the flash message for the view."""
```
`resolve_ai_credentials` keeps the current behaviour exactly:
`owner is None` → `("", True)`; `getattr(owner, "profile", None) is None` → `("", True)`;
`not profile.openai_integration_enabled` → `("", False)` (nothing is decrypted); otherwise `(profile.get_openai_api_key(), True)`.
New case: `SecretDecryptionError` → `logger.warning("Stored OpenAI key for user %s is unreadable", owner.pk)` and
return `("", True)`. `_openai_client` then uses the platform key, the same as for a user with no key.
**Call sites replaced:** `companies/services.py::run_company_intelligence_pipeline` (l.65–66, now
`api_key, openai_enabled = resolve_ai_credentials(company.owner)`), `analysis/services.py::track_company_competitors`
(l.162), `signals/collectors.py::NewsFundingCollector.collect` (l.136). Takes the owner, not `Company`, so
`common` does not import `companies`.

### 5.3 Throttled API endpoints (behaviour otherwise unchanged)
| View | Endpoint | `throttle_scope` |
| --- | --- | --- |
| `CompanyCreateAPIView` | `POST /api/companies/ingest/` | `ai_pipeline` |
| `CompanyReprocessAPIView` | `POST /api/companies/{id}/reprocess/` | `ai_pipeline` |
| `CompanySignalCollectAPIView` | `POST /api/companies/{company_id}/signals/collect/` | `ai_refresh` |
| `CompanyCompetitorTrackAPIView` | `POST /api/companies/{company_id}/competitors/track/` | `ai_refresh` |
Each view sets `throttle_classes = [ScopedRateThrottle]` and `throttle_scope`. No global default throttle is added.
(The paths match `apps/{companies,signals,analysis}/urls.py` and do not change.)
- **Rates** (`base.py` `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`): `ai_pipeline: os.getenv("THROTTLE_RATE_AI_PIPELINE", "10/hour")`,
  `ai_refresh: os.getenv("THROTTLE_RATE_AI_REFRESH", "30/hour")`.
- **`prod.py` must merge, not replace**: `REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_RENDERER_CLASSES": [...JSONRenderer]}`.
  Today it overwrites the whole dict, which would drop the throttle rates and make every throttled view raise `ImproperlyConfigured`.
- **Key / order:** per authenticated user id + scope. DRF checks permissions before throttles: unauthenticated → `403`
  (session auth, as today) and not counted. Requests for another user's company → counted, then `404`. Every accepted
  request counts, even an ingest of an existing company that does not re-enqueue.
- **`429` response** (DRF default, `Retry-After` header in seconds):
```json
{"detail": "Request was throttled. Expected available in 1260 seconds."}
```
- **Cache:** `base.py`: `CACHES` uses `django.core.cache.backends.redis.RedisCache` at `os.getenv("CACHE_URL")` when set,
  else `LocMemCache`. `prod.py`: always Redis, `CACHE_URL` default `redis://redis:6379/2` (db 0/1 are the Celery broker and results).
  `test.py`: `LocMemCache` explicitly, no Redis.

## 6. Async work
No new tasks. Existing tasks keep taking IDs and now get the key through `resolve_ai_credentials`. Celery workers
need `FIELD_ENCRYPTION_KEYS` (prod boot check).

## 7. LLM usage
No new prompts. The same key reaches `ai.py` as today, now decrypted only in memory, only when the integration is on,
just before the call. The key is never put in a prompt, log, task argument, serializer or exception message.

## 8. Security & tenancy
- The settings view only touches `request.user`'s profile (`get_or_create(user=request.user)`). There is no id in the URL, so no IDOR.
- User input → DB: the key (validated, encrypted) and two booleans. Nothing goes to the network on save.
- Secrecy: ciphertext at rest; `render_value=False`; `@never_cache` on the settings page; only the last 4 chars are shown.
  The existing `test_api_never_exposes_users_openai_key` must keep passing. A DB dump without the env key reveals nothing.
- Spend: per-user scoped throttles on the 4 endpoints. Celery beat jobs are not throttled (server-initiated).
- Residual risk: anyone with both the DB and the env key can decrypt. That is accepted for an app-level key.

## 9. Failure modes
| Failure | Behaviour | User sees |
| --- | --- | --- |
| `FIELD_ENCRYPTION_KEYS` missing/malformed in prod | `RuntimeError` at settings import | Deploy fails health check, no silent plaintext |
| Stored key undecryptable (key removed / dev `SECRET_KEY` changed) | resolver logs a warning, returns `("", True)` → platform key / fallback provider | Settings page state C; pipeline still runs |
| Migration reverse cannot decrypt | migration raises, transaction rolls back | Operator error, DB unchanged |
| Throttle exceeded | `429` + `Retry-After`; no task enqueued, no status change | `detail` message |
| Redis down (prod) | cache read raises → `500`. Not handled specially: `.delay()` on the same Redis would fail anyway | Generic error, same as today |
| OpenAI rejects user's key | unchanged: `_try_json_completion` logs, falls back to fallback provider, then the safe default | Generic results |

## 10. Test plan
- [ ] `crypto`: round-trip; ciphertext != plaintext; `MultiFernet` decrypts a token made with the 2nd key; bad token → `SecretDecryptionError`; empty key list → `ImproperlyConfigured`.
- [ ] Model: `set_openai_api_key("  sk-x…  ")` strips and encrypts; `set_openai_api_key("")` clears; raw column never equals plaintext.
- [ ] Resolver (same behaviour as today): no owner → `("", True)`; owner without profile → `("", True)`; disabled → `("", False)` even with a key, and does not decrypt (mock `decrypt_secret`, assert not called); enabled + key → `(key, True)`; unreadable → `("", True)` + warning log without key material.
- [ ] The three call sites pass the resolved key (update existing tests in `companies/tests/test_services.py` l.98–137 and `signals/tests/test_collectors.py` l.92 to use `set_openai_api_key`, and drop the tests of the removed private helpers).
- [ ] Settings GET: state A / B (hint `…abcd`, plaintext absent from HTML, no `value=` on key input) / C (patch the decrypt to raise).
- [ ] Settings POST: new key → 302 + "API key saved."; blank key keeps the existing key; remove → cleared + "API key removed."; toggle-only → "Settings saved."; invalid prefix / whitespace → 200, nothing written, submitted key not echoed; key + remove → non-field error.
- [ ] Settings requires login (302 to login); `Cache-Control` contains `no-cache`.
- [ ] Migration: forward encrypts an existing plaintext row; backward restores it (use `MigrationExecutor`, or test the forward/backward functions directly).
- [ ] Throttling, for each of the 4 views: N allowed, N+1 → `429` with `detail` and `Retry-After`, and `.delay` not called on the 429. Scopes are independent (exhausting `ai_refresh` does not block ingest); users are independent. Unauthenticated → 403. Cross-tenant → 404. **Note:** `SimpleRateThrottle.THROTTLE_RATES` is bound at import, so `override_settings` does not work. Use `monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {...})`. Add an autouse fixture in `conftest.py` that calls `cache.clear()`.
- [ ] Settings: `prod.py` `REST_FRAMEWORK` still contains `DEFAULT_THROTTLE_RATES` (import-level test with env set).

## 11. Work breakdown
**Backend**
1. Add `cryptography` to `requirements/base.txt`; `apps/common/crypto.py`; `FIELD_ENCRYPTION_KEYS` in base/dev/test/prod (§4.1).
2. Model change + migration `0003` (§4.2); check it with `makemigrations --check`.
3. `apps/common/services/credentials.py` (`AICredentials`, `resolve_ai_credentials`, `update_ai_settings`); replace the 3 call sites; delete the 4 private helpers.
4. `AccountSettingsForm` + `account_settings` view (`@never_cache`, context keys, messages) (§5.1).
5. `CACHES` in base/prod/test; throttle rates in base; fix the `prod.py` `REST_FRAMEWORK` merge; `throttle_classes` + `throttle_scope` on the 4 views.
6. Add `FIELD_ENCRYPTION_KEYS` and `CACHE_URL` placeholders (`sync: false`) to `render.yaml` for web + both workers. Leave `.env.production` / `docker-compose.prod.yml` to the human.

**Frontend**
1. `templates/account/settings.html`: render `messages`, states A–D from `key_state` / `key_hint` / `integration_enabled`, the remove checkbox, and field / non-field errors (copy and a11y come from `ux.md`).
2. `templates/index.html`: when a 429 comes back from ingest / reprocess / collect / track, show `detail` in the existing error area and re-enable the button. No automatic retry.
