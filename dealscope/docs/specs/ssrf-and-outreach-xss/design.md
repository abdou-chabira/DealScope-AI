# SSRF in the scraper & stored XSS in persona outreach — Design

- **Slug:** `ssrf-and-outreach-xss` · **Status:** Approved · **Date:** 2026-12-20
- **Owner agents:** architect → backend-engineer, frontend-engineer, test-engineer, security-reviewer (no new UX; copy is in this doc)

## 1. Problem & goal
**A. SSRF.** `POST /api/companies/ingest/` stores any URL, and the worker calls `requests.get` on it with redirects on
(`scraper.py` l.27 `scrape_company_profile`, l.81 `fetch_html`). Collectors and competitor tracking fetch more URLs that an
attacker controls: absolute hrefs found by `find_internal_link` (`urljoin`), competitor `website` values from the LLM, and
redirect targets. Data comes back to the attacker through `company.last_error = str(exc)` (a port-scan oracle), page
title/description, and `CompetitorSnapshot.pricing_summary`.
**B. Stored XSS.** `renderPersonaOutreach` (`templates/index.html` l.676-718) puts `msg.subject`/`msg.body` into
`innerHTML`. The payload does not need the LLM: the page `<title>` becomes `company.name` (entity-decoded by BS4), and
the fallback outreach in `ai.py` l.177-225 interpolates `name`.
**Done when:** every outbound request to a third-party URL goes through one validating, IP-pinning fetch layer. The 3 strict
xfail tests pass as normal tests. `last_error` only holds one of 3 fixed messages. No `innerHTML`/inline `<script>`
remains in the templates. Every HTML response carries an enforced CSP with `script-src 'self'`.

**Non-goals:** moving the inline CSS out of the templates (follow-up, §3 D6); following careers pages hosted on third-party
ATS domains (greenhouse/lever); an egress proxy; the unauthenticated health view that leaks `str(exc)` (`common/views.py`
l.25, follow-up); a JS test toolchain in CI.

**Assumptions / open questions:** see the end of the doc (§12).

## 2. Existing code touched
| Path | Why / what is reused |
| --- | --- |
| `apps/common/services/safe_fetch.py` (**new**) | the one outbound HTTP layer (§4) |
| `apps/common/services/scraper.py` | `scrape_company_profile` and `fetch_html` call `safe_get`; `find_internal_link` becomes same-site only |
| `apps/companies/serializers.py` | `CompanyCreateSerializer.validate_url` calls `check_url_syntax` |
| `apps/companies/tasks.py` | `run_company_pipeline`: generic `last_error`, details logged |
| `apps/analysis/services.py` | `replace_company_competitors` drops unsafe LLM `website` values |
| `apps/outreach/services.py` | `replace_outreach_messages`: clean, cap and coerce enums |
| `apps/common/text.py` (**new**) | `clean_text()` helper (§6.3) |
| `apps/common/middleware.py` (**new**) | `ContentSecurityPolicyMiddleware` |
| `config/settings/base.py` | `MIDDLEWARE`, `CONTENT_SECURITY_POLICY`, `CSP_REPORT_ONLY`, `SAFE_FETCH_*` limits |
| `templates/index.html`, `templates/account/settings.html` | inline `<script>` → static files; `style=` on JS-built nodes → CSSOM |
| `apps/common/static/common/js/{dashboard,settings}.js` (**new**) | the moved JS, renderers rewritten with DOM APIs |
| `apps/companies/migrations/000X_scrub_last_error.py` (**new**) | data migration (§5) |
| `requirements/base.txt` | pin `urllib3>=2.2,<3` (the pinning relies on urllib3 2 pool kwargs) |

## 3. Key decisions
| # | Decision | Options considered | Choice & rationale |
| --- | --- | --- | --- |
| D1 | Rebinding defence | (A) resolve, check, then let `requests` resolve again; (B) resolve once and connect to the validated IP | **B.** With (A) a TTL-0 record wins the race every time, which makes the check useless. Pinning costs one small adapter (§4.3). No TOCTOU gap is accepted. |
| D2 | Pinning mechanism | (A) subclass a urllib3 connection and override `_dns_host`/`_new_conn` (private API); (B) an `HTTPAdapter` that rewrites the URL host to the IP and passes `server_hostname`/`assert_hostname` through `init_poolmanager` (public urllib3 pool kwargs) | **B.** Public kwargs only. SNI, `Host` and cert hostname checks stay on the real name. One `Session` + adapter per hop, so pools are never shared between hosts. |
| D3 | Ports | (A) any port; (B) 80/443 only | **B.** Real company sites use default ports. Any other port turns the scraper into a port scanner of public hosts. Rejected with a clear 400. |
| D4 | DNS in the serializer | (A) resolve at ingest; (B) syntax-only check, no DNS | **B.** DNS would block the request thread (up to the resolver timeout), tests have no network, and the answer can change before fetch time. The serializer rejects the obvious cases (IP literals, localhost-style names, single-label names, ports). `safe_get` stays authoritative. |
| D5 | "Same-site" for `find_internal_link` | (A) same registrable domain (eTLD+1, needs `tldextract` + Public Suffix List); (B) same host, or a subdomain of the base host with a leading `www.` removed | **B.** No new dependency, no PSL download. `acme.com` accepts `acme.com`, `www.acme.com`, `jobs.acme.com`. It rejects `acme.io` and `evil.com`. ATS-hosted careers pages are lost (non-goal). |
| D6 | CSP and inline code | (A) per-request nonces on the inline blocks; (B) move the 2 inline scripts to static files, `script-src 'self'` | **B.** No per-request template plumbing, and the files can be cached. Styles keep `'unsafe-inline'` for now: there are 4 large `<style>` blocks plus `style=` attributes in the templates, and CSS cannot run script once `script-src` is strict. Externalising the CSS is a follow-up. |
| D7 | Report-only vs enforce | (A) `Content-Security-Policy-Report-Only` first; (B) enforce | **B.** We own every template. There is no reporting endpoint to collect reports, so report-only would mean no protection and no data. `CSP_REPORT_ONLY=true` is a rollback switch only. Dev enforces too, so violations show up early. |
| D8 | XSS test | (A) `node --test` + jsdom in CI; (B) a pytest static guard + a manual QA item | **B.** (A) adds `package.json`, a lockfile, a supply-chain surface, and a Node setup step (~15-25 s per CI run) for 2 renderers. The guard fails CI on any `innerHTML`/`insertAdjacentHTML`/`document.write`/inline `<script>`/`on*=` handler. |
| D9 | `last_error` granularity | (A) a message per cause (blocked/DNS/timeout/HTTP); (B) one merged "couldn't fetch" message | **B.** Separate "blocked" and "unreachable" messages would let an attacker probe which internal names resolve (e.g. `redis` vs a name that doesn't exist). |

## 4. Safe-fetch layer — `apps/common/services/safe_fetch.py`
```python
class FetchError(Exception): ...                 # non-transient; NOT a requests.RequestException -> never auto-retried
class UnsafeURLError(FetchError): ...            # destination blocked (scheme/port/creds/host/IP/redirect target)
class ResponseTooLargeError(FetchError): ...
class UnsupportedContentError(FetchError): ...

@dataclass(frozen=True)
class FetchResult:
    url: str              # final logical URL (hostname, not IP)
    status_code: int
    content_type: str
    text: str             # decoded with the charset from Content-Type, else utf-8, errors="replace"

def check_url_syntax(url: str) -> SplitResult      # pure, no I/O; raises UnsafeURLError(user_message)
def is_public_ip(ip: IPv4Address | IPv6Address) -> bool
def safe_get(url: str, *, timeout: tuple[float, float] = (5, 10), max_bytes: int = 2 * 1024 * 1024,
             max_redirects: int = 3, deadline_s: float = 20,
             resolver: Callable[[str, int], list[str]] = _resolve) -> FetchResult
```
Transient failures stay `requests` exceptions (`ConnectionError` incl. DNS failure, `Timeout`, `HTTPError` for status
>= 400), so `run_company_pipeline`'s `autoretry_for=(requests.RequestException,)` keeps working and blocked URLs fail fast.

### 4.1 `check_url_syntax` (shared by the serializer and every hop)
Uses `urlsplit`. Each rule raises `UnsafeURLError` with the user message in quotes.
1. scheme not `http`/`https` → "Only http:// and https:// URLs are supported."
2. `username` or `password` present → "Remove the username or password from the URL."
3. `port` not in `{None, 80, 443}` (a bad port string is also rejected) → "Custom ports aren't supported. Use the site's normal address."
4. hostname missing, longer than 253 chars, or IDNA encoding fails → "Enter a valid URL."
5. hostname with the trailing dot removed and lower-cased: it is `localhost`, has no dot (a single label such as `redis` or `db`), or
   ends in `.localhost`, `.local`, `.localdomain`, `.internal`, `.home.arpa`; **or** it is an IP literal (`ipaddress`,
   plus `socket.inet_aton` for legacy forms like `2130706433` / `0x7f.1`) that fails `is_public_ip` →
   "This URL points to a private or local network address and can't be analyzed."

### 4.2 `is_public_ip`
Unwrap IPv6 `ipv4_mapped` (`::ffff:127.0.0.1` → `127.0.0.1`) first. Return False if any of these hold: `not is_global`, `is_multicast`,
`is_private`, `is_loopback`, `is_link_local`, `is_reserved`, `is_unspecified`; or the address is in `64:ff9b::/96`,
`64:ff9b:1::/48` (NAT64) or `2002::/16` (6to4). Those prefixes embed an IPv4 address that a gateway could translate to
`169.254.169.254`. The checks overlap on purpose: `is_global` semantics changed in CPython 3.12.4/3.13.

### 4.3 Per-hop flow and pinning
```mermaid
flowchart TD
  A[url] --> B[check_url_syntax]
  B -->|ok| C["resolver(host, port): getaddrinfo, SOCK_STREAM"]
  C -->|no addrs / gaierror| X1[requests.ConnectionError]
  C --> D{every addr is_public_ip?}
  D -->|no| X2[UnsafeURLError]
  D -->|yes| E["new Session, trust_env=False, mount _PinnedIPAdapter(host, addrs[0])"]
  E --> F["GET, allow_redirects=False, stream=True, timeout=(5,10)"]
  F -->|301/302/303/307/308| G{hops < 3 and Location set?}
  G -->|yes| A2["next = urljoin(current logical url, Location)"] --> B
  G -->|no| X3["FetchError: too many redirects"]
  F -->|>=400| X4[requests.HTTPError]
  F -->|2xx| H[content-type + size checks, read stream] --> R[FetchResult]
```
- **Every** resolved address must be public: if one fails, the hop fails. A mix of public and private answers is treated as hostile.
- `_PinnedIPAdapter(HTTPAdapter)`: `__init__(hostname, ip)`. `init_poolmanager(...)` adds `server_hostname=hostname,
  assert_hostname=hostname` (urllib3 drops SSL kwargs for `http` pools). `send(request, **kw)` rewrites
  `request.url`'s netloc to the IP (`[v6]` bracketed, port kept if explicit), sets `Host: hostname[:port]`, then calls
  `super().send`. `verify=True` always (certifi CA bundle). The cert is checked against `hostname`, never the IP.
- `trust_env=False`: `HTTP(S)_PROXY`/`.netrc` from the environment are ignored, because a proxy would bypass the pin.
- Headers: `User-Agent: DealScopeBot/1.0`, `Accept: text/html,application/xhtml+xml;q=0.9,text/plain;q=0.5`. No cookies
  persist between hops (new session per hop).
- **Content type:** the main type must be `text/html`, `application/xhtml+xml` or `text/plain`. A missing type is accepted.
  Anything else → `UnsupportedContentError`.
- **Size:** `Content-Length` > `max_bytes` → `ResponseTooLargeError` before any read. Then `iter_content(65536)` counts
  **decoded** bytes (so a gzip bomb is capped too) and raises once past `max_bytes`. A wall-clock `deadline_s` checked in the loop
  raises `requests.Timeout`, which stops slow trickle responses. The response is always closed (`with` / `finally`).
- Limits come from settings with these defaults: `SAFE_FETCH_MAX_BYTES=2097152`, `SAFE_FETCH_MAX_REDIRECTS=3`.

### 4.4 Callers
- `scrape_company_profile(url)`: `result = safe_get(url)`, then it parses `result.text` as before. It **raises** (the pipeline
  needs to fail). `name = clean_text(title, 255, single_line=True) or inferred_name`; `description = clean_text(..., 5000)`.
- `fetch_html(url, timeout=15) -> str | None`: `safe_get(url, timeout=(5, timeout))`. It never raises. `UnsafeURLError` →
  `logger.info("Blocked outbound fetch to %s: %s", url, exc)`, any other `Exception` → `logger.debug`, and it returns `None` in both cases.
- `find_internal_link(base_url, html, keywords)`: for each matching anchor, `candidate = urljoin(base_url, href)` with
  the fragment removed. Skip it unless the scheme is http/https **and** `_same_site(base_url, candidate)`. Return the first
  candidate that passes, else `None`. `_same_site`: `root = base_host.removeprefix("www.")`; true if
  `cand_host == root or cand_host.endswith("." + root)` (lower-cased, trailing dot removed). Not a security boundary by
  itself, because `safe_get` still validates the result. Its job is to stop a page from steering fetches to other sites.
- `replace_company_competitors`: `website` is kept only if `check_url_syntax` passes, otherwise `""`. Then `track_competitor`
  reports `no_website`.

## 5. Data model
No schema change. **Data migration** `apps/companies/migrations/000X_scrub_last_error.py`: `RunPython` sets every non-empty
`last_error` to `MSG_PIPELINE_FAILED`, so existing rows may no longer leak scraped or internal text. The reverse is
`RunPython.noop` (the original text is gone on purpose). Existing outreach rows are left alone: the render fix neutralises them.

## 6. Behaviour changes
### 6.1 `POST /api/companies/ingest/` (contract otherwise unchanged)
`validate_url`: run DRF `URLField`, then `check_url_syntax(value)`. `UnsafeURLError` → `ValidationError(str(exc))`.
```json
// 400
{"url": ["This URL points to a private or local network address and can't be analyzed."]}
```
`202`/`401`/`403`/`429` stay as they are. `POST /api/companies/{id}/reprocess/` does not re-validate: the worker blocks the URL
and sets the generic message.

### 6.2 `last_error` (`apps/companies/tasks.py`), constants in `apps/companies/models.py`
| Exception | Stored message |
| --- | --- |
| `UnsafeURLError`, `requests.ConnectionError`/`Timeout`/`HTTPError`, `FetchError` (too many redirects) | `MSG_FETCH_FAILED` = "We couldn't fetch this website. Check that the URL is correct and the site is publicly reachable." |
| `ResponseTooLargeError`, `UnsupportedContentError` | `MSG_UNSUPPORTED_PAGE` = "This page is too large or isn't a web page we can analyze." |
| anything else | `MSG_PIPELINE_FAILED` = "Analysis failed because of an internal error. Try again later." |
Server side: `logger.warning("Pipeline failed for company %s (%s)", company.id, type(exc).__name__, exc_info=True)`.
No exception text goes to the DB. The task still re-raises, so retries are unchanged.

### 6.3 Server-side defence in depth — `apps/common/text.py`
`clean_text(value, max_len, *, single_line=False) -> str`: `str()` the value, NFC-normalise it, and remove C0/C1 control chars except
`\n`/`\t` (`single_line` also turns `\r\n\t` into spaces and collapses runs of whitespace). Then strip and cut to `max_len`. It
does **not** strip `<>`: escaping at render time is the fix, and this helper only limits size and junk.
Applied in `scrape_company_profile` (name 255 single-line, description 5000) and in `replace_outreach_messages`
(subject 255 single-line, body 4000). `persona_type`/`message_type` values outside `OutreachMessage.*.choices` are coerced to
the defaults (`vp_sales`/`cold_email`). Today raw LLM strings reach the DB and the UI labels.

### 6.4 XSS fix (frontend)
- Move the `<script>` block of `index.html` (l.634-887) to `apps/common/static/common/js/dashboard.js` and the one in
  `account/settings.html` (l.189-210) to `.../settings.js`. Load each with `{% load static %}<script src="{% static ... %}" defer></script>`.
  Both files are plain scripts (no modules, no build step). The prod image already runs `collectstatic` (`entrypoint.sh`).
- `renderPersonaOutreach`: `replaceChildren()` on the container. For each persona build `div.persona-block`, set
  `style.animationDelay` through CSSOM (CSP allows that), `h3.textContent = toPersonaLabel(p)`. For each message build
  `div.outreach-item` > `span.outreach-label` (textContent), an optional `div.outreach-subject` (textContent) and a
  `div` body with `textContent` (keep line breaks with the existing CSS, or add `white-space: pre-line`). Sort with
  `String(a.message_type || '')` so a missing type can't throw. The empty state uses `textContent`.
- `renderLiveReadiness`: build the same tree with `createElement`. The ring colour comes from the `bandColors[band]` lookup
  (whitelisted band) via `style.setProperty('--ring-color', ...)`. The deltas go in with `textContent`, after `Number.isFinite` (else `"N/A"`).
  `trendBadgeFromDelta` returns an element, not a string.
- Afterwards no `innerHTML`, `outerHTML`, `insertAdjacentHTML` or `document.write` is left anywhere. The `style="width: {{ score }}%"`
  attribute in the template can stay (it is a server-rendered integer, and styles allow `'unsafe-inline'`).

### 6.5 CSP — `apps/common/middleware.py::ContentSecurityPolicyMiddleware`
Placed directly after `SecurityMiddleware`. When the response `Content-Type` starts with `text/html` and the header isn't
already set, it sets `Content-Security-Policy` (or `...-Report-Only` if `settings.CSP_REPORT_ONLY`) to
`settings.CONTENT_SECURITY_POLICY`:
```
default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com;
font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; object-src 'none';
base-uri 'none'; form-action 'self'; frame-ancestors 'none'
```
JSON API responses get no CSP (not needed). Django admin and the DRF browsable API get the same policy (QA item §10).

## 7. Async work & LLM usage
No new tasks or prompts. All tasks keep taking IDs. `FetchError` subclasses are not retried, transient `requests` errors are
(unchanged). The LLM still sees scraped text, but `company.name` is now cleaned and capped before it reaches the prompts or the
fallback templates. LLM `website` output is never fetched unless it passes `check_url_syntax`, and then `safe_get`.

## 8. Security & tenancy
Tenancy is unchanged. User input reaches the network only via `Company.url` → `safe_get`. Second-order URLs (hrefs, redirects,
LLM websites) go through the same per-hop checks, and the attacker only ever gets back content from public hosts. HTML
output: Django autoescaping (server side) plus `textContent` (client side) plus a strict `script-src`. Residual risks: style injection
via `'unsafe-inline'` (low, no script); IPv6 hosts that egress firewalls miss (see §11 ops); third-party public content
proxied back via snapshots (by design).

## 9. Failure modes
| Failure | Behaviour | User sees |
| --- | --- | --- |
| URL blocked at ingest | 400, nothing stored, no task | field error (§4.1) |
| Host resolves private at fetch time / rebinding / redirect to private | `UnsafeURLError`, no retry; collectors get `None` | `MSG_FETCH_FAILED` / no signal |
| DNS failure, timeout, 5xx | `requests` exception, task retries (max 2) | `MSG_FETCH_FAILED` |
| Response > 2 MiB, or a PDF/image | `ResponseTooLargeError` / `UnsupportedContentError` | `MSG_UNSUPPORTED_PAGE` |
| LLM timeout | unchanged: fallback templates (now with a cleaned `name`) | generic outreach |
| Redis down | unchanged (`.delay()` fails → 500) | generic error |
| CSP breaks a page | set `CSP_REPORT_ONLY=true` and restart while fixing | page works, console warnings |

## 10. Test plan
**`apps/common/tests/test_safe_fetch.py`** (inject `resolver=`; patch `requests.adapters.HTTPAdapter.send` to capture
`request.url`/`Host` and return a fake streamed `Response`; no network)
- [ ] `check_url_syntax` rejects `ftp://`, `user:pw@`, `:6379`, `:8080`, `localhost`, `x.localhost`, `redis`, `db.internal`,
      `127.0.0.1`, `2130706433`, `0x7f.1`, `[::1]`, `[::ffff:169.254.169.254]`, `[fd00::1]`, `10.0.0.1`, `100.64.0.1`; it accepts `https://acme.com`, `http://acme.com:443`.
- [ ] `is_public_ip` is False for `169.254.169.254`, `127.0.0.1`, `0.0.0.0`, `224.0.0.1`, `::1`, `fe80::1`, `fc00::1`, `::ffff:10.0.0.1`, `64:ff9b::a9fe:a9fe`, `2002:7f00:1::`; True for `93.184.216.34`, `2606:4700::1111`.
- [ ] A resolver returning `["93.184.216.34", "10.0.0.5"]` → `UnsafeURLError`, `send` not called.
- [ ] **Rebinding:** the resolver returns a public IP on call 1 and `127.0.0.1` on call 2. One hop → resolver called once, and the captured
      `request.url` host is the public IP while the `Host` header is `acme.com`. Assert the adapter has `server_hostname == "acme.com"` for https.
- [ ] Redirect 302 → `http://169.254.169.254/` → `UnsafeURLError`; a relative Location is resolved against the logical URL; 4 hops → `FetchError`.
- [ ] Size: `Content-Length: 3000000` → `ResponseTooLargeError` with no read; a chunked body over the cap → raises; `application/pdf` → `UnsupportedContentError`.
- [ ] `trust_env` is False on the session; `allow_redirects=False` and `stream=True` are passed.
**Scraper / callers** (update `test_scraper.py`: patch `scraper.safe_get` instead of `requests.get`)
- [ ] `fetch_html` returns `None` on `UnsafeURLError` and never raises; `scrape_company_profile` propagates `UnsafeURLError`.
- [ ] `find_internal_link`: relative → same host; `https://jobs.acme.com/x` accepted; `https://evil.com/pricing`,
      `http://169.254.169.254/pricing`, `javascript:pricing()` rejected → next match or `None`; base `www.acme.com` accepts `acme.com`.
- [ ] `replace_company_competitors` stores `""` for `http://10.0.0.1`, `javascript:x` and `https://x:8080`.
- [ ] Profile name with `\x00`/newlines/300 chars → cleaned single line ≤ 255.
- [ ] `replace_outreach_messages` caps subject/body and coerces unknown `persona_type`/`message_type`.
**API / tasks**
- [ ] Drop the xfail on `test_ingest_rejects_internal_network_urls`. All 3 return 400 with a `url` error, `.delay` not called. Add `[::1]` and `:8080` cases.
- [ ] `run_company_pipeline` with the pipeline raising `UnsafeURLError("...10.0.0.5...")`, `ConnectionError`, `ResponseTooLargeError` and `KeyError` →
      the exact constant from §6.2 each time, and the stored text contains neither the IP nor the exception text. `UnsafeURLError` is not retried.
- [ ] The data migration function rewrites a non-empty `last_error` and leaves `""` alone.
- [ ] Existing cross-tenant/auth tests stay green.
**XSS / CSP**
- [ ] `apps/common/tests/test_frontend_guard.py`: reads `templates/**/*.html` and `apps/common/static/common/js/*.js`, and fails on
      `innerHTML|outerHTML|insertAdjacentHTML|document.write`, `<script>` without `src`, and ` on[a-z]+=` attributes.
- [ ] `GET /` (logged in), `/accounts/login/`, `/account/settings/` → `Content-Security-Policy` contains `script-src 'self'` and
      `object-src 'none'`; `GET /api/companies/` has no CSP header; `CSP_REPORT_ONLY=True` switches the header name.
- [ ] Rendered `/` contains `common/js/dashboard.js` and no inline script body.
- [ ] **Manual QA:** serve a page titled `<img src=x onerror=alert(1)>` with no LLM key, ingest it, and check that the outreach shows the literal text
      with no alert and no CSP violation in the console. Also check the readiness ring and animation, the settings page submit button,
      `/admin/` login and the Google Fonts loading.

## 11. Work breakdown
**Backend**
1. `safe_fetch.py` (§4.1-4.3) + pin `urllib3` + `SAFE_FETCH_*` settings + `test_safe_fetch.py`.
2. `scraper.py` callers and `find_internal_link` same-site (§4.4); update `test_scraper.py`.
3. `apps/common/text.py::clean_text`; apply in `scrape_company_profile`, `replace_outreach_messages`; competitor `website` check.
4. Serializer validation (§6.1); remove the xfail.
5. `last_error` constants + task change (§6.2) + data migration (§5).
6. `ContentSecurityPolicyMiddleware`, `CONTENT_SECURITY_POLICY`/`CSP_REPORT_ONLY` in `base.py`, `MIDDLEWARE` entry.

**Frontend**
1. Move the scripts to `common/js/dashboard.js` and `settings.js` (no behaviour change), then load them with `defer`.
2. Rewrite `renderPersonaOutreach` and `renderLiveReadiness` with DOM APIs (§6.4).
3. Add the frontend guard test, then do the manual QA pass with the CSP enforced in dev.

**Ops follow-ups (human, outside the repo)**
- On EC2: require **IMDSv2** (`HttpTokens=required`) and set `HttpPutResponseHopLimit=1`, so containers can't get a token even if an SSRF slips through.
- Egress: in the security group / NACL / `iptables` for the worker hosts, block outbound traffic to `169.254.0.0/16`, RFC 1918, `100.64.0.0/10` and
  `fd00::/8`, except the DB/Redis endpoints that are actually needed. Allow only 80/443 to the internet from Celery workers.
- Check that Redis/Postgres require auth and aren't reachable from the worker network beyond what they need.

## 12. Open questions (human)
- [ ] Is losing careers pages on ATS domains (greenhouse.io, lever.co) acceptable for now (D5)? If not: add an explicit ATS host allow-list later.
- [ ] Is the 2 MiB / 20 s / 3-redirect budget right for the sites you target?
- [ ] OK to keep `style-src 'unsafe-inline'` until a separate CSS-extraction PR?

## 13. Follow-ups
- **Job-board domains (D5):** same-site-only link following loses careers/pricing pages hosted on third-party domains
  (greenhouse.io, lever.co, ...). Accepted for now. If needed later, add an explicit ATS host allow-list; every fetch still goes through `safe_get`.
