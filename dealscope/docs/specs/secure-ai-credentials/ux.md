# Secure AI credentials & spend throttling — UX

- **Slug:** `secure-ai-credentials` · **Contract:** `design.md` §5.1 (settings page) and §5.3 (429s)
- **Files affected (frontend):** `templates/account/settings.html`, `templates/index.html`

## 1. Job to be done
When I connect my own OpenAI key (or have been told to slow down), I want to see exactly what is saved and what is
happening, so I can trust that my key is safe and know when I can run the next analysis.

## 2. Primary flows
**A. Save or change a key (settings)**
1. Header "Account" link opens `/account/settings/`. Page shows the current key state (A, B or C).
2. User pastes a key into "OpenAI API key" and presses **Save settings**. (Decision: keep the integration on or off.)
3. Success: 302 back to the page, a flash message appears at the top of the card and receives focus. State is now B.
4. Failure: page re-renders (200) with an error summary at the top (focus moved to it) and an inline error on the field.
   The key field is empty, so the user pastes it again.

**B. Keep, remove, or replace a key**
1. State B shows "Key saved, ending in …abcd". Leaving the key field blank and saving keeps the key.
2. To remove: tick "Remove saved key", save. Flash "API key removed." State becomes A.
3. To replace: paste a new key, save. Do not tick remove (otherwise the "not both" error shows).

**C. Run an analysis and get throttled (dashboard)**
1. User submits a URL (or later triggers reprocess / collect / track).
2. Server answers 429. The status line says how long to wait, the button re-enables, nothing retries by itself.
3. User waits and presses Analyze again (decision point: wait or do something else).

## 3. Layout

### 3.1 Settings page
Keep the existing centred glass card (`.card`, max-width 480px, brand, h1, back link). Add, top to bottom:
flash/error region, integration toggle, key group (label, hint line, input, helper), remove row (states B and C only),
submit, back link. Increase `.card` max-width to 520px so the hint line does not wrap on desktop.

```
+------------------------------------------------+
| [logo] DealScope AI                            |
| Account Settings                               |
| Control whether your account uses OpenAI ...   |
|                                                |
| [ok] API key saved.                  <- flash  |  role=status, tabindex=-1, focused
|                                                |
| [x] Use OpenAI for my analyses   <- toggle row |
|     Off: DealScope uses its built-in fallback. |
|                                                |
| OpenAI API key                                 |
| (lock) Key saved, ending in ...abcd  <- hint   |  state B only
| [ sk-...                                  ]    |  empty, type=password, no value
| Leave blank to keep your current key.          |  helper (B)
|                                                |
| [ ] Remove saved key             <- B and C    |
|                                                |
| [        Save settings        ]                |
|            <- Back to dashboard                |
+------------------------------------------------+
```

### 3.2 Dashboard
No new component. The existing `#status` paragraph under the ingest form carries the 429 message (see section 7).
It becomes a live region. The raw JSON `<details>` still receives the response body for debugging.

## 4. Settings page: states A to E

Shared rules
- Key input: `type=password`, never has a `value`, `autocomplete="off"`, placeholder `sk-...`, `spellcheck=false`.
  Add `autocapitalize="off"`. Label is "OpenAI API key" (visible, associated via `for`).
- Hint line (B only): lock glyph, then text "Key saved, ending in …abcd" (server string). The hint sits above the
  input, in `--text-muted` with the last four characters in `--text` and `font-variant-numeric: tabular-nums`. The glyph is
  decorative (`aria-hidden="true"`); the meaning is in the text.
- Remove checkbox: same row pattern as `.toggle-row` but lighter (no background) so it does not compete with the main
  toggle. Label "Remove saved key". 20px box, 40px tall row.
- Integration toggle relation: the toggle governs *use*, the key governs *what is used*. Helper under the toggle:
  - on: "DealScope sends company text to OpenAI to write summaries and outreach."
  - off: "DealScope will use its built-in fallback and will not call OpenAI."
  Do this statically as one line: "Turn off to stop sending company text to OpenAI. DealScope then uses its built-in fallback."
  (no JS needed; static copy covers both cases).
- Toggle off plus key saved (B): the server adds "Your key is kept but not used while the integration is off." Render it as
  a muted info line directly under the hint (not as a warning). It reflects the **persisted** value (`integration_enabled`),
  so it does not change as the user clicks the checkbox before saving. Do not disable the key input when the toggle is off;
  users may want to save a key first and enable later.

| State | What the user sees | Copy |
| --- | --- | --- |
| **A. No key** | Toggle, empty key input, helper. No hint, no remove checkbox. | Helper: "Optional. Paste a key that starts with "sk-". DealScope stores it encrypted and only shows the last 4 characters." |
| **B. Key saved** | Hint line, empty input, helper, remove checkbox. | Hint: "Key saved, ending in …abcd". Helper: "Leave blank to keep your current key. Paste a new key to replace it." Extra when integration off: "Your key is kept but not used while the integration is off." |
| **C. Unreadable** | Warning block (`--warn` border and a "Warning" text prefix with a triangle glyph) in place of the hint, empty input, remove checkbox. | Warning: "A key is saved but can't be read. Enter it again or remove it." Helper: "Paste your key again to replace it." While C persists the pipeline silently uses the platform fallback, so add one muted line below the warning: "Until then, DealScope uses its default AI settings." (new, see API requests, purely static text and optional) |
| **D. Validation error** | Error summary at the top of the card (focused), inline error under the key field, key input empty, checkboxes keep the submitted values, hint reflects the saved key. Input border `--error`, `aria-invalid="true"`, `aria-describedby` points to the error and the helper. | Field: "That doesn't look like an OpenAI key. Keys start with "sk-" and contain no spaces." Non-field: "Enter a new key or remove the saved one, not both." Summary heading: "Fix the problem below to save." (for two errors: "Fix the problems below to save.") |
| **E. Saved** | After redirect, flash at the top of the card, state A or B below it. | "API key saved." / "API key removed." / "Settings saved." (exact server strings) |

Error summary content: a list where each item is the server string. The field error item is a link to the key input
(`href="#id_openai_api_key"`). The non-field item is plain text, since it applies to two fields.

Other states
- **Loading**: server-rendered, no async. On submit, disable the button and set its label to "Saving…" and `aria-busy="true"` to stop
  double submits. Re-enabled automatically on page load; also restore on `pageshow` (back button cache).
- **Partial data**: n/a. The page always has all context keys.
- **Network error / 4xx / 5xx**: normal browser navigation errors. Django's own 403 (CSRF) and 500 pages apply.
  Not handled in-page; no JS fetch is used. Acceptable because the form is a plain POST.
- **AI unavailable / fallback**: a key stored does not imply AI works. Helper copy never says "connected" or "verified".
  Use "saved", not "active". (Keys are not checked against OpenAI on save; see Non-goals.)
- **Many items / long content**: one hint, a few lines of text. The hint must not overflow: `overflow-wrap:anywhere` on the
  hint and error lines. Long server errors wrap.

## 5. Microcopy

| Element | Copy |
| --- | --- |
| Page title / h1 | Account Settings |
| Lead | Choose whether DealScope uses OpenAI for your analyses, and optionally add your own key. |
| Toggle label | Use OpenAI for my analyses |
| Toggle helper | Turn off to stop sending company text to OpenAI. DealScope then uses its built-in fallback. |
| Key label | OpenAI API key |
| Key helper (A) | Optional. Paste a key that starts with "sk-". DealScope stores it encrypted and only shows the last 4 characters. |
| Key helper (B, C) | Leave blank to keep your current key. Paste a new key to replace it. |
| Remove label | Remove saved key |
| Submit | Save settings (busy: Saving…) |
| Back link | ← Back to dashboard |
| Flash strings | "API key saved." · "API key removed." · "Settings saved." (server) |
| Errors | server strings in section 4, unchanged |

Existing label in `form.openai_integration_enabled.label` and `form.openai_api_key.label` come from the form; the
template should render its own label text above, or the backend sets those labels to the values here. Simplest: the
template hard-codes the labels. No API change required.

## 6. AI trust and secret handling
- Show only what the server sends: "ending in …abcd". Never show a masked string of fixed bullets that implies the key is
  recoverable. No "show key" or "copy key" button.
- Say what the toggle does in plain words (what data goes to OpenAI), so users can make an informed decision.
- Distinguish "saved" from "working". No success claim beyond "saved".
- State C is the only place where the product reveals that the user's key is not being used; the muted line explains the
  consequence (the platform default is used) so users do not assume their key is in use.
- Fallback marking elsewhere in the dashboard stays as defined by existing specs (badge "Estimated — AI unavailable").
- Paste safety: `autocomplete="off"` and `type=password` keep password managers and shoulder-surfing in check. After
  any POST (valid or not) the field is empty, which the user will see. Helper in state D adds no extra copy.

## 7. Dashboard: handling `429`

Applies to all four triggers (ingest now; reprocess, signal collect and competitor track whenever their buttons exist).
Put the logic in one helper so the four never diverge.

```js
function formatWait(seconds) {            // seconds is a positive integer
  if (seconds < 60) return 'less than a minute';
  const m = Math.ceil(seconds / 60);
  if (m < 60) return `about ${m} minute${m === 1 ? '' : 's'}`;
  const h = Math.ceil(seconds / 3600);
  return `about ${h} hour${h === 1 ? '' : 's'}`;
}
function throttleMessage(res) {
  const s = parseInt(res.headers.get('Retry-After'), 10);
  return Number.isFinite(s) && s > 0
    ? `You've reached the hourly limit for this action. Try again in ${formatWait(s)}.`
    : `You've reached the hourly limit for this action. Try again in a little while.`;
}
```

Rules
- Read `Retry-After` from the response header (seconds). Do not parse the number out of `detail` and do not show `detail`
  to the user ("Request was throttled. Expected available in 1260 seconds." is raw seconds).
  If the header is missing (proxy stripped it), use the fallback sentence above.
- Examples: 1260 s becomes "Try again in about 21 minutes." 45 s becomes "Try again in less than a minute."
  5400 s becomes "about 2 hours" (round up so the user never retries too early).
- Handle `429` **before** the generic `!res.ok` branch. Parse the body with `.catch(() => ({}))`; the current code calls
  `res.json()` without a guard.
- Status line: class `status error`, text from `throttleMessage`. Button: `setLoading(false)`. Do not start polling, do not call
  `setInterval`, do not schedule a retry timer, do not count down live (a countdown would spam screen readers).
  Keep the input value so the user can resubmit.
- Do not clear existing readiness and outreach results on a 429 (currently the submit handler clears them before the
  request). Move the clearing to after a successful 2xx so a throttled click does not wipe the last result.
- Do not disable the button for the wait period. The user may be wrong about timing, and the server is the authority.
  A press after the wait works; a press before just shows the message again.
- Raw JSON `<details>` may still receive the body (existing behaviour).
- Network error: "Couldn't reach DealScope. Check your connection and try again." (replaces "Network error").
- Other 4xx/5xx: "Something went wrong (error {status}). Try again in a moment." plus the raw body in the details.
  403: "Your session has expired. Log in again and retry." with the login link text appended is out of scope.

Other-trigger copy (same helper, different noun is not needed; the sentence is action-neutral).

| State for the four actions | What the user sees |
| --- | --- |
| Empty | unchanged |
| Processing 202 | unchanged ("Pipeline started · fetching company data…") |
| Throttled | the status line above, no spinner, button enabled |
| Throttled while polling an earlier job | polling is a GET and is not throttled; unaffected |

## 8. Accessibility

**Settings**
- Keyboard order: skip nothing; flash/errors region (focusable via script only) → integration checkbox → key input →
  remove checkbox (when present) → Save settings → Back link → footer link.
- Focus management: the server renders one `div#form-feedback` at the top of the form only when there are messages or errors.
  It has `tabindex="-1"`. A small inline script focuses it on load when it exists (`feedback.focus()`), which makes screen
  readers read it. Flash: `role="status"`. Errors: `role="alert"` (and heading text first). Do not use both on one element.
- Inline error is linked with `aria-describedby="id_openai_api_key_error id_openai_api_key_help"`; input gets `aria-invalid="true"` in state D.
- Hint line is real text in the DOM and referenced by `aria-describedby` from the input, so "ending in …abcd" is read on focus.
- The "…" in the hint is read as "dot dot dot" by some readers. Wrap as `<span aria-hidden="true">…</span><span class="sr-only">ending in </span>`
  is overkill; keep the server string "Key saved, ending in …abcd" intact, and accept this.
- Toggle row: the whole row is the label's click target (existing `for` pairing). Row height at least 44px.
- Contrast on the dark theme: `--text` (#eaf0fb) and `--text-muted` (#93a1bd) on `--bg-0` are above 4.5:1. `--error` (#fb7185) and
  `--warn` (#fbbf24) are used as text on a dark surface and pass; error and warning always carry a text prefix ("Error" /
  "Warning" visually-hidden or visible) and a glyph, never colour alone. The input placeholder (#5b6885, about 3.3:1) is
  decorative only; the helper text carries the meaning. Raise the placeholder to `--text-muted` at 70% opacity if possible.
- Focus ring: add `:focus-visible { outline: 2px solid var(--accent-3); outline-offset: 2px }` to buttons, links and checkboxes.
  The current `input:focus` removes the outline and relies on a faint glow; keep the glow but add the border colour at 0.9 alpha.
- Reduced motion: existing rule disables animation and transitions; keep it. The flash fades in only when motion is allowed.

**Dashboard**
- Make `#status` a live region: `role="status" aria-live="polite" aria-atomic="true"`. The 429 message is announced once.
  `role="alert"` is not used (it is not an urgent failure).
- After a 429, focus stays on the Analyze button (it was the last focused element and is re-enabled). No focus jump.
- `aria-busy` on the form during the submit, removed on every exit path including 429.
- Status text colour `--error` is paired with the sentence itself; no icon is needed, the text says "limit reached".

## 9. Responsive (under 640px)
- Settings card: padding 1.25rem, width 100%, max-width none. Body padding 1rem.
- Hint and error lines wrap; the key input is full width with 16px font to stop iOS zoom (current 0.98rem is 15.7px;
  set `font-size: 1rem` on inputs).
- Tap targets: toggle row, remove row and submit are at least 44px tall.
- Page footer is fixed and can overlap the card at 360px. Make it `position: static` under 640px with a top margin.
- Dashboard status text wraps and is centred; the 429 sentence fits in two lines at 360px.

## 10. Acceptance criteria

**Settings page**
- [ ] State A shows the empty key input, helper A, no hint and no "Remove saved key".
- [ ] State B shows "Key saved, ending in …abcd", the remove checkbox, helper B; with integration off it also shows "Your key is kept but not used while the integration is off."
- [ ] State C shows "A key is saved but can't be read. Enter it again or remove it." with a text/glyph prefix, and the remove checkbox.
- [ ] State D: the page returns 200, the key input has no `value`, the field error and non-field error use the exact server strings, the checkboxes show submitted values, the hint reflects the saved key.
- [ ] State E: after save the flash shows "API key saved.", "API key removed." or "Settings saved." and the page is state A or B.
- [ ] The page HTML never contains the plaintext key; the key input has no `value` attribute in any state.
- [ ] A flash or error region exists only when there are messages; it receives focus on load; flash is `role="status"`, errors are `role="alert"`; never both.
- [ ] Key input has a visible label, `autocomplete="off"`, `aria-invalid` in state D and `aria-describedby` for hint, helper and error.
- [ ] The submit button is disabled and labelled "Saving…" while submitting, and restored on `pageshow`.
- [ ] No meaning is carried by colour alone (warning and error have text/glyph prefixes).
- [ ] Visible `:focus-visible` ring on every interactive element; tab order matches section 8.
- [ ] Layout works at 360px with no horizontal scroll; tap targets at least 44px.
- [ ] `prefers-reduced-motion: reduce` disables animation.

**Dashboard 429**
- [ ] A 429 response reads the `Retry-After` header; 1260 shows "Try again in about 21 minutes."; 45 shows "less than a minute"; 5400 shows "about 2 hours"; singular "1 minute" and "1 hour" are correct.
- [ ] With no `Retry-After` header the message is "You've reached the hourly limit for this action. Try again in a little while."
- [ ] The raw `detail` text ("Expected available in … seconds") is not shown in the status line.
- [ ] After a 429 there is no `setInterval`, no polling fetch, no automatic retry, and no countdown.
- [ ] The button is re-enabled, `aria-busy` is cleared, the URL input keeps its value, and previous results are not wiped.
- [ ] `#status` has `role="status"` and `aria-live="polite"`; the 429 message is announced once.
- [ ] A body that is not JSON does not throw (guarded `res.json()`).
- [ ] Network failure shows "Couldn't reach DealScope. Check your connection and try again."
- [ ] The same helper handles ingest, reprocess, signal collect and competitor track.

## 11. API requests
None required; the contract is used as is, and all server strings in §5.1 are kept exactly.
Optional, low priority:
1. Expose a server-rendered "Until then, DealScope uses its default AI settings." line in state C. It is static text, so the
   template can contain it without a backend change; listed only so backend and tests know it exists.
2. Confirm `Retry-After` is exposed on same-origin responses (it is; no CORS involved). If a reverse proxy strips it, the
   fallback sentence is used.
