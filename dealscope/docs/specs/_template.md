# <Feature name> — Design

- **Slug:** `<slug>` · **Status:** Draft | Approved | Implemented · **Date:** YYYY-MM-DD
- **Owner agents:** architect → backend-engineer, ux-designer, frontend-engineer, test-engineer, security-reviewer

## 1. Problem & goal
<Who has what problem; what success looks like (measurable if possible).>

**Non-goals:** <explicitly out of scope>

**Assumptions / open questions:**
- [ ] <question needing a human answer>

## 2. Existing code touched
| Path | Why / what is reused |
| --- | --- |
| `apps/.../services.py` | <function reused or extended> |

## 3. Key decisions
| Decision | Options considered | Choice & rationale |
| --- | --- | --- |
| | | |

## 4. Data model
```python
class Thing(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="things")
    ...

    class Meta:
        indexes = [...]
        constraints = [...]
```
**Migration impact:** <new table / new nullable field / backfill / reversible?>

## 5. API contract
### `POST /api/companies/{id}/things/`
- **Auth:** `IsAuthenticated`, company must belong to `request.user` (else 404)
- **Request:** `{"field": "string, required, max 255"}`
- **Response `201`:**
```json
{"id": 1, "field": "..."}
```
- **Errors:** `400` validation · `401` unauthenticated · `404` not found / not owner · `429` throttled

## 6. Async work
| Task | Trigger | Input | Idempotency | Retry | Schedule |
| --- | --- | --- | --- | --- | --- |

## 7. LLM usage
- **Purpose / prompt sketch:** ...
- **Expected JSON:** `{...}` · **Validation:** ... · **Fallback default:** ...
- **Untrusted input handling:** scraped text delimited + truncated to N chars
- **Cost:** ~N tokens/call × M calls/day

## 8. Security & tenancy
<How ownership is enforced; what user input reaches network / LLM / DB / HTML; rate limits.>

## 9. Failure modes
| Failure | Behaviour | User sees |
| --- | --- | --- |
| Scrape fails | | |
| LLM unavailable | | |

## 10. Test plan
- [ ] Happy path: ...
- [ ] Cross-tenant: other user's company → 404
- [ ] Unauthenticated → 401/403
- [ ] Edge: ...

## 11. Work breakdown
**Backend**
1. ...

**Frontend**
1. ...
