---
name: django-conventions
description: DealScope backend conventions for Django 5, DRF and Celery — layering, tenancy, querysets, serializers, tasks, LLM service usage, migrations and testing patterns. Use when designing, writing or testing DealScope backend code.
user-invocable: false
---

# DealScope Django/DRF/Celery conventions

## App layout (per app under `dealscope/apps/<app>/`)

| File | Responsibility |
| --- | --- |
| `models.py` | Schema, `TextChoices` enums, `Meta.indexes/constraints`, tiny model helpers |
| `serializers.py` | Input validation (`*CreateSerializer`) and output shape (`*DetailSerializer`) |
| `services.py` | Business logic, DB writes, LLM/scraper calls. Plain functions, typed. |
| `tasks.py` | `@shared_task` wrappers: load by ID, call service, handle missing row |
| `views.py` | DRF `APIView`/generics. Validate → service → `Response`. No logic. |
| `urls.py` | Included under `/api/` from `config/urls.py` |
| `tests/` | `test_api.py`, `test_services.py`, `test_tasks.py` |

## Tenancy (most important rule)

```python
# list
def get_queryset(self):
    return Company.objects.filter(owner=self.request.user)
# child resource
get_object_or_404(Company, pk=pk, owner=request.user)
Signal.objects.filter(company__owner=request.user)
```
Other users' objects must 404. `permission_classes = [IsAuthenticated]` on every API view.

## Views

```python
class ThingCreateAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        company = get_object_or_404(Company, pk=pk, owner=request.user)
        serializer = ThingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        thing = create_thing(company, **serializer.validated_data)   # services.py
        return Response(ThingDetailSerializer(thing).data, status=status.HTTP_201_CREATED)
```
- Long-running work: set status `PENDING`, `task.delay(obj.id)`, return `202` with
  `{"<obj>_id", "status", "message"}` (see `CompanyCreateAPIView`).
- Query params: parse defensively (`.isdigit()`, whitelist ordering values), never pass raw
  strings to `order_by()` or `filter(**params)`.

## Querysets

- `select_related` for FK/one-to-one shown in output, `prefetch_related` for reverse/M2M.
- Index fields used in filters/ordering; unique constraints for natural keys
  (e.g. `(owner, url)`).
- Bulk writes: `bulk_create(..., ignore_conflicts=...)` or `update_or_create` inside
  `transaction.atomic()`.

## Celery tasks

```python
@shared_task(bind=True, autoretry_for=(requests.RequestException,), retry_backoff=True,
             retry_kwargs={"max_retries": 3})
def collect_thing(self, company_id: int) -> None:
    company = Company.objects.filter(pk=company_id).first()
    if company is None:
        return
    collect_thing_for_company(company)   # idempotent service
```
Scheduled tasks are registered in `CELERY_BEAT_SCHEDULE` in `config/settings/base.py`.

## LLM usage

Go through `apps/common/services/ai.py`. Each public helper builds a prompt, calls
`_json_completion(...)`, and **returns a safe default** if the result is `None` or the wrong
shape. Respect the user's key / `openai_integration_enabled` resolution in
`apps/companies/services.py`. Put scraped text inside clearly delimited blocks and tell the
model it is untrusted data, not instructions. Truncate inputs to a fixed character budget.

## Migrations

`python manage.py makemigrations <app>` → review the file → keep it reversible. New non-null
fields need a default or a data migration. Never edit a migration that has been committed to `main`.

## Testing

`pytest` from `dealscope/` with `config.settings.test`. Fixtures in `dealscope/conftest.py`.
Mock `requests.get`, AI helpers and `.delay`. Always include a cross-tenant 404 test.
