---
name: ui-conventions
description: DealScope frontend and UX conventions — design tokens, component patterns, async/polling states, safe DOM rendering, CSRF fetch helper and accessibility rules for the Django-template + vanilla-JS UI. Use when designing or building DealScope UI.
user-invocable: false
---

# DealScope UI conventions

The UI is `dealscope/templates/index.html` (dashboard) plus `registration/*` and
`account/settings.html`. Dark "aurora" theme, glassy surfaces, Inter + Space Grotesk.

## Design tokens (from `:root` in index.html) — always use these

| Token | Use |
| --- | --- |
| `--bg-0`, `--bg-1` | Page background |
| `--surface`, `--surface-2` | Cards / hover surfaces |
| `--border`, `--border-strong` | Hairlines / emphasis |
| `--text`, `--text-muted` | Body / secondary text |
| `--accent`, `--accent-2`, `--accent-3`, `--grad` | Primary actions, highlights |
| `--success`, `--warn`, `--error` | Status (always paired with a text label) |
| `--radius`, `--shadow` | Shape and elevation |
| `--font`, `--display` | Body / headings |

Readiness bands map to colour **and** a word: hot → `--success` "Hot", warm → `--warn` "Warm",
cold → `--text-muted` "Cold".

## UI states every data component needs

| State | Pattern |
| --- | --- |
| Empty | One-line explanation + the primary action |
| Processing (`202`) | Skeleton or spinner + "Analysing example.com…"; poll with backoff |
| Success | Content; announce completion via `aria-live` |
| Partial / fallback AI | Content + muted badge "Estimated — AI unavailable" |
| Error | What happened + what to do + Retry button |

## Safe rendering

```js
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);            // use textContent, never innerHTML
  node.append(...children);
  return node;
}
function safeUrl(u) {
  try { const p = new URL(u); return ['http:', 'https:'].includes(p.protocol) ? p.href : null; }
  catch { return null; }
}
```

## Fetch with CSRF

```js
function getCookie(name) {
  return document.cookie.split('; ').find(r => r.startsWith(name + '='))?.split('=')[1];
}
async function api(path, { method = 'GET', body } = {}) {
  const res = await fetch(path, {
    method,
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') ?? '' },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.detail || `HTTP ${res.status}`), { status: res.status, data });
  return data;
}
```

## Polling `202` jobs

Interval 1.5s → ×1.5 backoff, cap 10s, max ~40 attempts; stop on terminal status
(`completed`/`failed`), on error, and on `visibilitychange` → hidden.

## Accessibility checklist

- Semantic `button`/`a`/`form`/`label`; visible `:focus-visible` ring using `--accent`.
- `aria-live="polite"` region for status; `aria-busy="true"` on loading containers.
- Text contrast ≥ 4.5:1 on `--bg-0`; `--text-muted` only for secondary text.
- `@media (prefers-reduced-motion: reduce)` disables aurora/ring animations.
- Layout works at 360px; tap targets ≥ 40px.
