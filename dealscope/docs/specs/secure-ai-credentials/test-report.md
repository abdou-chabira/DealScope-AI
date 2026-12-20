# Test report: secure-ai-credentials

Final run (from `dealscope/`): `257 passed, 6 xfailed in 2.47s`. `ruff check .` and `ruff format --check .` are clean.
The 6 xfails are older, unrelated DEFECT markers in `test_ai.py` and other files. None are new.

## Coverage mapped to design section 10

| Plan item | Tests |
| --- | --- |
| crypto: round trip, ciphertext differs, 2nd-key decrypt, bad token, empty key list | `test_credentials.py` (existing), plus `test_encryption_at_rest.py` (nondeterministic tokens, first key encrypts, token unreadable once its key is dropped) |
| Model: strip + encrypt, clear, raw column | `test_credentials.py`, `test_encryption_at_rest.py` (raw SQL read of the column shows ciphertext; the plaintext column no longer exists) |
| Resolver: all cases | `test_credentials.py` (existing, not duplicated) |
| Three call sites | `test_credential_callers.py`: pipeline (all 4 AI steps), tracker and news collector get `(key, True)` when on and `("", False)` when off. The old private helpers are gone. |
| Settings GET states A, B, C | `test_account_settings.py`: hint `…CDEF`, plaintext absent, no `value=` on the key input, remove checkbox only in B and C, integration-off note, C via garbage token and via a patched decrypt error |
| Settings POST (state E and D) | new key, replace, blank keeps, toggle-only, remove (including an unreadable key), strip, PRG 302, flash shown once; 4 invalid keys (prefix, short, whitespace, over 255) give 200 with no write, no echo and persisted `key_state`; key plus remove gives the non-field error; exact form error copy |
| Login required, `no-cache` | GET and POST redirect to login with no write; `Cache-Control` checked |
| Per-user scope | a forged `user` or `user_id` in the POST body is ignored; another user's key or hint never appears |
| Migration 0003 | `MigrationExecutor` (`django_test_migrations` is not installed). Forward encrypts a padded key and leaves empty rows alone. Backward restores plaintext. Backward raises `SecretDecryptionError` on a bad token and rolls back. The schema is restored to head afterwards. |
| Throttling, 4 views | 429 + `Retry-After` + `detail` and no `.delay` call after the limit; unauthenticated gets 401/403 and is not counted; users independent; scopes independent (4 pairs); endpoints in the same scope share a budget; cross-tenant is 404 and counted, with a 429 after the limit; GETs not throttled. Rates are set by monkeypatching `ScopedRateThrottle.THROTTLE_RATES`. |
| Settings guards | `test_settings_guards.py` runs `config.settings.prod` in a subprocess: no keys, blank keys, one malformed key, or a malformed key in a list all refuse to boot. A valid list keeps its order, keeps `DEFAULT_THROTTLE_RATES`, keeps the JSON renderer and uses the Redis cache. Rates are read from the env. Dev derives a valid key. Test settings use LocMem. |

## Mutation checks (original files copied to the scratchpad and restored with `cp`, then verified with `cmp`)
1. `prod.py` `REST_FRAMEWORK` merge removed: 2 settings-guard tests failed.
2. `update_ai_settings` clears the key when the new key is blank: 2 settings tests failed (`blank_key_keeps...`, `toggle_only...`).
3. `throttle_scope` removed from `CompanySignalCollectAPIView`: 4 throttling tests failed.

## Not covered
- A real Redis cache backend. The tests use LocMem and only check the prod backend setting. Cross-worker sharing is untested.
- Browser behaviour (focus, the aria wiring, the index.html 429 display). There are no JS tests in the repo. These need manual QA against `ux.md`.
- `render.yaml` placeholders and the human step of putting `FIELD_ENCRYPTION_KEYS` into the prod env files. Deploy blocker, not testable here.
- The `rotate_encryption_keys` command. It is a non-goal.

## Defects found
None in the new feature. All behaviour matched design.md and every new test passed on the first real run.
Observations, not defects:
- An over-255 character key shows Django's default max-length message, not the contract's "doesn't look like an OpenAI key" copy. The error is still on the key field, and nothing is written. Owner: backend, if the exact copy is wanted. The test asserts only the error element.
- The throttle counts every accepted request, including a duplicate ingest and 404s on another tenant's company. That is as designed. It means probing foreign ids uses the user's own budget.
