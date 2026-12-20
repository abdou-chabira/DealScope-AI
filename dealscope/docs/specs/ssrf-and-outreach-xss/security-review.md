# Security review: ssrf-and-outreach-xss  (2026-12-20, commit 0ade460 + uncommitted working tree on `fix/ssrf-and-outreach-xss`)
Verdict: PASS (after fix round 2, verified by the orchestrator: no Critical, High or Medium open; residual risks and human-owned ops items listed under "Resolution (fix round 2)" at the end)

Scope: `git diff` (20 files) plus the untracked files: `apps/common/services/safe_fetch.py`, `apps/common/text.py`,
`apps/common/middleware.py`, `apps/common/static/common/js/{dashboard,settings}.js`, `apps/companies/migrations/0004_scrub_last_error.py`
and the new tests. Contract: `design.md` sections 4 to 8. Relevant suites pass locally (`apps/common apps/companies apps/outreach apps/analysis`: 415 passed, 3 unrelated `ai.py` xfails).
`bandit` and `pip-audit` are not installed, so they were not run. `.env` exists in `dealscope/` and was not read.

## Status of the original findings
- **[HIGH] SSRF in the scraper and collectors: CLOSED.** Every outbound fetch of a user- or page-influenced URL now goes through
  `safe_get` (a grep for `requests.`, `urllib`, `httpx`, `urlopen` and `http.client` in `apps/` finds no other caller; the only
  `httpx` user is the OpenAI SDK, which talks to a fixed `settings` base URL). The resolve-once, validate-all, pin-to-IP design works,
  redirects are checked again on every hop, and `last_error` only ever holds one of the 3 fixed messages.
- **[HIGH] Stored XSS in persona outreach: CLOSED.** No HTML-string sinks remain. All API data goes in through `textContent` or text nodes,
  and an enforced `script-src 'self'` CSP is set on every HTML response, including 404s and 500s.

## Findings

### [MEDIUM] `deadline_s` does not bound slow responses; a malicious site can hold a Celery worker for hours
- Location: `apps/common/services/safe_fetch.py:233-240` (headers are read inside `session.get` and the deadline is never checked there), `:197-202` (the deadline is only checked after a full 64 KiB chunk). No `time_limit` or `soft_time_limit` is set on any task (`config/settings/base.py`, `apps/companies/tasks.py:24-29`).
- Issue: design section 4.3 says the wall-clock deadline "stops slow trickle responses". It does not. `iter_content(65536)` calls urllib3 `read(65536)`, which waits for 64 KiB or EOF. Each `recv` resets the 10 s read timeout, so the loop body (and its deadline check) does not run until the chunk is full. The status line and headers are read before `_read_limited` starts, so they are not covered at all. Reproduced against a loopback server (`deadline_s=1`, `timeout=(1, 1)`):
  - body of 40 bytes, 1 byte every 0.25 s: raised `Timeout` only after **10.0 s**
  - headers sent 1 byte every 0.2 s: **completed** after **15.8 s**, with no deadline error.
  In production, a server that sends 1 byte every 9 s can stay inside the read timeout for about 65 KiB of headers (http.client limit) plus a 2 MiB body, up to 4 times per pipeline (redirect hops). That is days per task.
- Exploit scenario: a tenant ingests `https://attacker.example/` (allowed: public host, port 443) 10 times an hour (`ai_pipeline` throttle). Each task blocks a worker slot. The beat-driven collectors (`apps/signals/collectors.py:58,66,96,125,133`) and competitor tracking keep re-fetching the same company and competitor URLs on schedule, so the slots stay taken. Soon every Celery worker is stuck, and the pipeline, signals and tracking stop for **all** tenants. This is availability only: no data is exposed and the SSRF stays closed.
- Fix (both parts recommended):
  1. Set a hard backstop in `config/settings/base.py`. It covers the header phase and any future fetch path:
     ```python
     CELERY_TASK_SOFT_TIME_LIMIT = int(os.getenv("CELERY_TASK_SOFT_TIME_LIMIT", "120"))
     CELERY_TASK_TIME_LIMIT = int(os.getenv("CELERY_TASK_TIME_LIMIT", "150"))
     ```
     and map `celery.exceptions.SoftTimeLimitExceeded` to `MSG_FETCH_FAILED` in `_public_error_message`.
  2. Make `deadline_s` real inside `safe_get`. Start a `threading.Timer(remaining, _abort)` before `session.get`. `_abort` calls `sock.shutdown(socket.SHUT_RDWR)` on the pooled connection, which interrupts a blocked `recv`. Cancel the timer in the `finally`. Also lower `CHUNK_SIZE` to 8 KiB. Add a loopback test with a trickling header server that asserts the call fails within `deadline_s + 1` s.
- Owner: backend

### [LOW] The retry pattern brings back the "blocked vs. unresolvable" oracle that D9 meant to remove
- Location: `apps/common/services/safe_fetch.py:217-219` (DNS failure raises `requests.ConnectionError`, which is retried) vs `:225` (a private answer raises `UnsafeURLError`, which is not retried). `apps/companies/tasks.py:26-34` (`autoretry_for=(requests.RequestException,)`, and each retry resets `status=PROCESSING`). `apps/companies/serializers.py:101-102` (`updated_at` is exposed).
- Issue: `last_error` is identical for both cases, but the behaviour around it is not. A name that resolves to a private IP fails once and stays `failed`, with `updated_at` close to `created_at`. A name that does not resolve goes `failed → processing → failed` twice more, with backoff, and ends with a later `updated_at`. The tenant can observe this by polling `GET /api/companies/{id}/`.
- Exploit scenario: the attacker ingests multi-label candidate names that pass `check_url_syntax` (for example split-horizon names such as `db.prod.corp.example.com`). From the status and timestamp pattern they learn which names exist in the internal DNS view. Impact is limited: there is no connection and no content, single-label and `.internal`/`.local` names are already rejected at ingest, and the request rate is throttled.
- Fix: treat "DNS returned nothing / gaierror" as a non-transient `FetchError`, not `requests.ConnectionError` (`safe_fetch.py:217,219,223`). A blocked name and a nonexistent name then fail the same way. Real connect errors and timeouts against public IPs stay retryable. Update `test_tasks.py` / `test_safe_fetch.py` to match.
- Owner: backend

## Hardening suggestions (not blocking)
- **Serializer accepts full-width and enclosed-digit IP literals.** `http://１２７.０.０.１/` and `http://①②⑦.0.0.1/` pass `check_url_syntax` (and get stored), because the IP-literal check runs before IDNA/NFKC mapping (`safe_fetch.py:135` vs `:141`). `safe_get` still blocks them: verified with the real resolver, both raise `UnsafeURLError`. So the only effect is a stored row and a wasted task. Fix: run `_parse_ip_literal(ascii_host)` again after `_ascii_host`.
- **Raise the `urllib3` floor** in `requirements/base.txt` from `>=2.2` to `>=2.6.3`. The decompression-bomb and redirect-decompression fixes in the urllib3 2.6.x line are what make the "decoded bytes are capped" claim hold for the streaming path. The local venv has 2.8.1, so it is fine today, but the range allows older versions. Run `pip-audit -r requirements/base.txt` in CI.
- **Celery time limits for every task** (see the Medium finding). They are also the right backstop for LLM calls.
- `Competitor.name`/`reason` from the LLM are stored without `clean_text`/length caps (`apps/analysis/services.py:35-37`). They are rendered only as JSON via `textContent`, so this is not XSS, but cap them the same way as outreach for consistency.
- `CSP_REPORT_ONLY` is env-driven. Log a startup `WARNING` when it is true in `prod.py`, so a rollback that was never reverted is visible.
- `templates/index.html:576` uses `rel="noopener"`. Add `noreferrer` to match the checklist. Prod already sends `Referrer-Policy: same-origin`, so nothing leaks today.
- `safeUrl` in `dashboard.js` is defined and exposed but never used. Either use it for the next data-driven link, or drop it so it doesn't suggest coverage that isn't there.

## Checked and OK
**SSRF**
- Parser differentials: `check_url_syntax` rejects any whitespace, control char or backslash (`:114`), userinfo (`evil.com@127.0.0.1`), `%` in the host (zone ids), bad or explicit non-80/443 ports, and `#@` tricks (`127.0.0.1#@evil.com` resolves to `127.0.0.1` and is rejected). Uppercase schemes are normalised. Even if `requests`/`urllib3` parsed the host differently, it would not matter: `_PinnedIPAdapter.send` (`:170-176`) **replaces the whole netloc** with the validated IP, so the TCP destination is always the IP resolved from `urlsplit(...).hostname`.
- IP encodings (31-case probe): decimal `2130706433`, octal `017700000001`, hex `0x7f.1`, short `127.1`, `0`, `0.0.0.0`, `[::]`, `[::ffff:127.0.0.1]`, `[::ffff:7f00:1]`, IPv4-compatible `[::127.0.0.1]`, NAT64 `64:ff9b::/96` and `64:ff9b:1::/48`, 6to4 `2002::/16`, Teredo `2001::/32`, `100.64/10`, `198.18/15`, `192.0.0/24`, `fc00::/7`, `fe80::/10`, multicast, broadcast and `2001:db8::/32` are all rejected. `ⓛocalhost`, `localhost.`, `redis.`, `xn--` junk and `*.internal` are rejected after IDNA.
- DNS rebinding / multiple records: resolved once per hop. **All** answers must be public (`:224`), and the connection is pinned to `parsed[0]`. DNS names such as `169.254.169.254.nip.io` pass syntax but are blocked at `_fetch_hop`.
- Redirects: `allow_redirects=False`, manual follow with `urljoin` on the logical URL, and the full `check_url_syntax` + resolve + validate cycle on every hop. Protocol-relative `//169.254.169.254/` becomes an IP literal and is rejected. An https-to-http downgrade can only reach a public host. The cap of 3 hops is enforced.
- Pool reuse: a new `Session` and `_PinnedIPAdapter` per hop, closed with the response (`:227-253`). No module-level pool, so a connection cannot be reused across hosts.
- Proxies: `trust_env=False`. Verified with `HTTP_PROXY`/`http_proxy`/`ALL_PROXY` pointing at a loopback "proxy": the request went to the pinned target and the proxy got 0 hits.
- TLS: `verify=_CA_BUNDLE` (True by default), with `server_hostname`/`assert_hostname` set to the real host. The integration tests prove SNI and cert checks on the hostname, not the IP.
- Size and type: `Content-Length` pre-check, decoded-byte cap, content-type allow-list, response always closed.
- Second-order paths: `find_internal_link` is same-site only and http(s) only (`scraper.py:121-143`), and the result still goes through `safe_get`. LLM competitor `website` must pass `check_url_syntax` (`analysis/services.py:19-27`) and is then fetched only via `fetch_html` → `safe_get`. Legacy `Company.url`/`Competitor.website` rows are blocked at fetch time.
- Leaks: `last_error` is mapped to 3 constants (`tasks.py:14-20`). Only `type(exc).__name__` and the traceback go to the server logs. Migration 0004 scrubs old rows. `/healthz` no longer returns `str(exc)`. No other serializer exposes error text.
- Test-only knobs: `allow_local_network` exists only in `conftest.py`/`pytest.ini` and still restricts traffic to loopback. `_ALLOWED_PORTS`, `_CA_BUNDLE` and the `is_public_ip` override are module constants or monkeypatches with no settings or env path, so production cannot reach them. `SAFE_FETCH_MAX_*` from env only set limits, and every hop is still validated.

**XSS / CSP**
- `templates/` and `apps/*/static/`: no `innerHTML`/`outerHTML`/`insertAdjacentHTML`/`document.write`/`eval`/`on*=`/inline `<script>`/`|safe`/`mark_safe`/`autoescape off`. `test_frontend_guard.py` enforces this in CI.
- `el(tag, className, ...children)` takes no attribute object and uses no `Object.assign` on elements. `className` is always a constant or a whitelisted value (`bandClass`, `trendLabelFromDelta`). Children go through `Node.append`, so strings become text nodes. Data cannot set `innerHTML` or an `on*` handler. The `__proto__` persona key is harmless (only `personaOrder` keys are rendered), and the server now coerces `persona_type` to the enum anyway.
- `window.DealScope` exposes 3 pure functions with no state or secrets. No user-controlled markup exists that could clobber it. Acceptable.
- `{{ company.url }}` href (`index.html:576`): `Company.url` has always been validated by DRF/Django `URLField` (schemes `http/https/ftp/ftps`, since the first commit), so no `javascript:` legacy rows can exist. CSP `script-src 'self'` would block one anyway. Autoescaping covers the attribute context.
- CSP header verified with the test client on `/` (200), a 404, a 500 from a raising view, `/admin/login/`, the DRF browsable API (`text/html`) and `/accounts/login/`: all are enforced. The policy holds: `default-src 'self'`, `script-src 'self'` (no `unsafe-inline`/`unsafe-eval`), `object-src 'none'`, `base-uri 'none'`, `form-action 'self'`, `frame-ancestors 'none'`. `style-src 'unsafe-inline'` is an acceptable residual risk: there is no HTML injection point left to carry CSS, and CSS cannot run script under this `script-src`. The report-only switch defaults to enforce.
- `clean_text`: NFC, C0/C1 controls stripped, single-line collapse, caps (name 255, description 5000, subject 255, body 4000). Enums are coerced. It correctly does not try to be an HTML sanitiser.

**Other checklist items touched by this change**
- Tenancy unchanged: tasks take IDs, and `allow_local_network` cannot be reached in prod. Ingest and reprocess keep `IsAuthenticated` + `ScopedRateThrottle`.
- No new raw SQL, subprocess or pickle. No secrets in the diff (`trustme` is dev-only).

## Re-verification (fix round 1)
Date 2026-12-20. Code: commit 0ade460 plus the uncommitted working tree on `fix/ssrf-and-outreach-xss` (watchdog `_Deadline`, `FetchTimeoutError`/`DNSResolutionError`, Celery limits, hardening items).
Evidence: loopback-only probes in `/private/tmp/claude-501/s/228718812907/scratchpad/rev/` (`p1.py` to `p3.py` re-run, plus the new `p4.py` watchdog break-probes and `p5.py` task/oracle/soft-limit probes), run with the scratchpad venv (Python 3.14.7, urllib3 2.8.1, requests 2.34.2). HTTPS used a `trustme` CA with `_CA_BUNDLE` monkeypatched in the probe. Relevant suites: `apps/common apps/companies apps/outreach apps/analysis`: 427 passed, 3 xfailed (unrelated `ai.py` defects).

Original probes, re-run: `p1` gives the same results as round 1. 43 hostile URLs are rejected, and the only accepted ones are public/DNS names plus the known full-width/enclosed-digit literals, which `p2` shows `safe_get` still blocks. The env-proxy bypass still gets 0 proxy hits. `p3`: CSP is enforced on 200/404/500/admin/DRF/login. The plain-HTTP trickle cases from round 1 now fail at **1.0 s** with `FetchTimeoutError` (they took 10.0 s and 15.8 s before).

### Finding 1 [MEDIUM] deadline does not stop slow-trickle responses: **OPEN** (fixed for http://, not for https://)
Watchdog break-probes (`p4.py`, `deadline_s=1`, `timeout=(5, 10)`):

| Case | Result |
|---|---|
| http, body trickled 1 B / 0.2 s | 1.00 s, `FetchTimeoutError` |
| http, headers trickled 1 B / 0.2 s | 1.01 s, `FetchTimeoutError` |
| **https, body trickled 1 B / 0.2 s** | **81.4 s**, raised only after the server finished |
| **https, headers trickled 1 B / 0.2 s** | **86.7 s**, raised only after the server finished |
| https, TLS handshake dripped at ~100 B/s via relay | 1.01 s (bounded by the capped timeout, not by the watchdog, see below) |
| 3 redirect hops of 0.6 s each | 1.01 s (one deadline spans all hops) |
| resolver blocking 2 s | 2.01 s, then `FetchTimeoutError` with no connection (expected: `getaddrinfo` cannot be interrupted) |

- Root cause: `apps/common/services/safe_fetch.py:229-233` registers the socket returned by `_new_conn()`. urllib3 then wraps it (`urllib3/connection.py:853` → `:904-922`), and CPython's `SSLSocket._create` calls `sock.detach()` (`ssl.py:1013`) **before** the handshake. From then on the registered object has fd -1, so `_shutdown` (`:203-207`) raises `OSError: Bad file descriptor`, which is swallowed. The watchdog never reaches any HTTPS connection. The post-read `deadline.passed` check (`:408`) only turns the result into `FetchTimeoutError` once the peer stops on its own. The slow handshake *is* bounded, but only because CPython's `do_handshake` treats the socket timeout as a whole-call deadline, and `_bounded` (`:296-299`) caps it at the time left. That protection does not extend to `recv_into` after the handshake, where every byte resets the timeout.
- Impact: real targets are almost all `https://`. An attacker with a free certificate gets back the round-1 behaviour, with each fetch bounded only by the header and body caps × 10 s per byte. The Celery hard limit (150 s) now caps how long a worker slot can be held, so the round-1 "hours/days" outcome is reduced to 150 s per task. That cap creates the new Medium below.
- Tests miss it: every case in `apps/common/tests/test_safe_fetch_deadline.py` uses `http://` (`:87`).
- Fix (verified in `p5.py --dupfix`, which applies the change as a probe-local monkeypatch; app code was not edited): register a **`dup()`** of the raw socket. The dup shares the TCP connection, survives `detach()`, and holds the fd open, so the fd number can never be reused while the timer is alive. Close the dups in `stop()`. With this change, all 7 cases above stay within deadline + 0.02 s (DNS excepted), including https body and https headers at 1.00 s and 1.01 s:
  ```python
  # _HTTPConn/_HTTPSConn._new_conn
  sock = super()._new_conn()
  deadline.register(sock.dup())
  return sock
  # _Deadline.stop(), after cancel/join
  with self._lock:
      socks, self._sockets = self._sockets, []
  for s in socks:
      s.close()
  ```
  Add HTTPS variants (trustme is already a dev dependency) of the trickled-body and trickled-headers tests to `test_safe_fetch_deadline.py`.
- Owner: backend

Other watchdog properties checked and OK:
- **Timer vs. completion race / pooled sockets:** 300 fetches with `deadline_s` between 1 and 16 ms (the deadline lands right around completion), each followed by a normal fetch: 0/300 follow-up failures. A late timer cannot touch a later fetch. Each `_Deadline` only knows its own socket objects. `stop()` cancels and joins the timer before `safe_get` returns. Shutdown is done on socket objects (a closed object has fd -1, so it is a no-op), not on fd numbers. The pool is per hop and closed with the session, so there is no shared pool for it to reach.
- **Watchdog during pin/connect:** if the deadline passes during resolution, `register()` sees `expired` and shuts the new socket down at once (`:198-200`). The connect timeout is capped at the time left (`MIN_IO_TIMEOUT` 50 ms floor). No request goes out after the deadline.
- **Thread leaks:** 64 concurrent fetches (half trickling, half fast): `max_elapsed` 1.01 s, 0 live `Timer` threads afterwards. One short-lived daemon timer per `safe_get`, always joined in `finally` (also on `SoftTimeLimitExceeded`).
- **Truncation:** a socket that was shut down and looks like EOF is never returned as a body (`:408`).

### Finding 2 [LOW] retry pattern distinguishes blocked from unresolvable hosts: **CLOSED**
- `_fetch_hop` (`safe_fetch.py:311-320`) maps `gaierror`/`OSError`, an empty answer and a non-IP answer to `DNSResolutionError(FetchError)`. That class is not a `requests.RequestException`, so it is not in `autoretry_for` (`apps/companies/tasks.py:28`). `UnsafeURLError` takes the same path.
- End to end through `run_company_pipeline.apply()` with `getaddrinfo` patched (`p5.py`), for NXDOMAIN, a private answer and an empty answer: all three end in `state=FAILURE`, `status=failed`, the same `last_error` ("We couldn't fetch this website..."), **exactly 1 resolution** (no retries), and 2-8 ms each. `CompanyDetailSerializer` exposes no other field that differs between them. The detailed exception text ("DNS resolution failed for <host>") only goes to the server log (`tasks.py:46`).
- `FetchTimeoutError` also maps to `MSG_FETCH_FAILED` and is not retried. The remaining timing signal is the internal resolver's own latency, which is about the same for NX and existing internal names. Not a meaningful oracle.

### Celery backstop: adequate for `getaddrinfo`, but it creates new issues
- `CELERY_TASK_SOFT_TIME_LIMIT=120` / `CELERY_TASK_TIME_LIMIT=150` are applied: `config/celery.py:8` uses the `CELERY` namespace, and `app.conf` and every task report `soft=120 hard=150`. The worker runs the default prefork pool (`docker-compose.prod.yml` worker command, no `-P`), so the hard limit is enforced by the parent process killing the child. That works even when the child is blocked in `getaddrinfo`, while the soft-limit signal only fires once the C call returns. Together with the stub resolver's own timeouts, this is an adequate backstop for DNS. Note: the limits are silently ignored if anyone switches to `-P solo`/`threads`/`gevent`. Pin `-P prefork` in the compose command.

### NEW [MEDIUM] The global 150 s hard limit kills the nightly fan-out tasks, so one tenant's slow site skips every other tenant
- Location: `config/settings/base.py:130-131` (global limits), `apps/signals/tasks.py:22-33` and `apps/analysis/tasks.py:18-29` (beat tasks that loop over **all** companies of all tenants in one task, scheduled at `base.py:132-140`), `apps/common/services/scraper.py:76-91` (`fetch_html` catches `Exception`, so `SoftTimeLimitExceeded` is swallowed: `p5.py` shows `fetch_html` returns `None` when the soft limit fires).
- Issue: `collect_signals_for_all_companies` and `track_all_competitor_changes` now have 150 s in total for every company in the system. The soft limit at 120 s is swallowed (by `fetch_html`, and again by the per-company `except Exception` in the loop), so the loop goes on until the hard limit kills the worker child at 150 s. Every company after that point in the (unordered) `.iterator()` gets no signals or competitor tracking that night. Each company costs up to 5 `fetch_html` calls (`apps/signals/collectors.py:58,66,96,125,133`) at up to 20 s each, even once Finding 1 is fixed.
- Exploit scenario: a tenant adds 2 companies whose HTTPS sites trickle (or just respond slowly within 20 s per fetch). Each costs about 100 s per nightly run, so the shared 150 s budget is used up and the batch is killed every night. Collection and tracking stop for all other tenants. While Finding 1 is open, one company is enough: its first fetch blocks until the soft limit. Even without an attacker, ordinary growth will soon exceed 150 s, so this is also a functional regression. It is availability only, with no data exposure.
- Fix: fan out. The beat task should only enqueue per-company tasks, which already exist (`collect_signals_for_company_task`, `track_competitor_changes_for_company`), so the limits apply to each company:
  ```python
  @shared_task
  def collect_signals_for_all_companies() -> int:
      ids = list(Company.objects.values_list("id", flat=True))
      for cid in ids:
          collect_signals_for_company_task.delay(cid)
      return len(ids)
  ```
  Also re-raise `SoftTimeLimitExceeded` before the generic handlers in `fetch_html` and the per-item `except Exception` blocks (`scraper.py:89`, `apps/companies/services.py:81,101`, `apps/analysis/services.py:182`, the two fan-out loops): `except SoftTimeLimitExceeded: raise`.
- Owner: backend

### NEW [LOW] `run_company_pipeline` can be hard-killed with status stuck at `processing`, so the new `SoftTimeLimitExceeded` handling is bypassed
- Location: `apps/companies/tasks.py:44-49` handles `SoftTimeLimitExceeded`, but the slow parts of the pipeline (collectors, competitor tracking) run under the broad excepts listed above, which swallow it (`apps/companies/services.py:79-82,98-102`, `scraper.py:89`). The test `test_tasks.py:77` only checks the case where the pipeline function itself raises.
- Issue / scenario: homepage, collectors and competitor tracking (2 fetches per LLM-listed competitor, and the homepage can influence that list) can take more than 150 s against slow sites. The soft limit is swallowed, the hard limit kills the child, and the `except` in the task never runs. `status` stays `processing` and `last_error` stays empty, with no end state the UI can show. This only affects the tenant's own row, so it is Low. It is fixed by the same "re-raise `SoftTimeLimitExceeded`" change above. Optionally, a periodic sweep can mark rows that have been `processing` for longer than `CELERY_TASK_TIME_LIMIT` as failed with `MSG_FETCH_FAILED`.
- Owner: backend

### Hardening items from round 1
- urllib3 floor `>=2.6.3,<3.0`: **done** (`requirements/base.txt`).
- Competitor `name`/`reason` caps via `clean_text` (255 / 1000) and `_safe_website` syntax check: **done** (`apps/analysis/services.py:20-39`).
- CSP report-only startup warning: **done** (`apps/common/apps.py`). It fires when `CSP_REPORT_ONLY and not DEBUG`.
- `rel="noopener noreferrer"`: **done** (`templates/index.html:576`).
- Celery time limits: **done**, with the caveats above.
- Not addressed (still non-blocking): full-width/enclosed IP literals accepted by `check_url_syntax` (still blocked by `safe_get`, see `p1`/`p2`). `safeUrl` in `dashboard.js` is still unused.

### Re-verification summary
| Item | Status |
|---|---|
| Finding 1 [MEDIUM] slow trickle | **Open**: fixed for http, bypassed for https (watchdog targets a socket that was detached). Fix: register `sock.dup()` |
| Finding 2 [LOW] blocked vs. unresolvable oracle | **Closed** |
| NEW [MEDIUM] global hard limit truncates the nightly all-tenant batches | **Open**: fan out per company and re-raise `SoftTimeLimitExceeded` |
| NEW [LOW] pipeline hard-killed and stuck in `processing` | **Open** |

Verdict: **PASS WITH FIXES**. No Critical or High issue. The SSRF and stored-XSS closures from round 1 still hold.

## Resolution (fix round 2, verified by the orchestrator)
Re-ran the reviewer's `p4.py` probe against the round-2 code (no `--dupfix`):

| Case (deadline 1.0 s) | Before round 2 | After round 2 |
| --- | --- | --- |
| https trickled body | 81.4 s | 1.01 s → `FetchTimeoutError` |
| https trickled headers | 86.7 s | 1.01 s → `FetchTimeoutError` |
| https slow handshake / redirect chain | 1.01 s | 1.01 s |
| Timer race (300 follow-up fetches) / 64 concurrent | 0 failures / 0 live timers | 0 failures / 0 live timers |

- Finding 1 [MEDIUM] slow-trickle deadline: **Closed** (watchdog registers `sock.dup()`; https regression tests + fd-leak test added).
- Finding 2 [LOW] blocked-vs-unresolvable oracle: **Closed** (round 1).
- NEW [MEDIUM] nightly jobs truncated by the hard limit: **Closed** — nightly jobs fan out one task per company.
- NEW [LOW] pipeline stuck in `processing`: **Closed** — `SoftTimeLimitExceeded` re-raised past every broad `except`; covered by a test.
- Accepted residual: `getaddrinfo` cannot be interrupted (slow DNS overshoots the fetch deadline); bounded by the Celery soft/hard limits with the prefork pool.
- Human-owned: add `-P prefork` to the worker command in `docker-compose.prod.yml`; IMDSv2 + egress rules (design §12).

Final state: `pytest -q` → 506 passed, 3 xfailed (unrelated `ai.py` defects); ruff lint + format clean; no missing migrations.
