## What & why
<!-- One or two sentences: the problem and the change. Link the spec if there is one: dealscope/docs/specs/<feature>/ -->

## How it was verified
- [ ] `ruff check . && ruff format --check .`
- [ ] `pytest` — paste the summary line:
- [ ] `python manage.py makemigrations --check --dry-run`
- [ ] Manually checked in the browser (if UI changed)

## Security & data
- [ ] New querysets are scoped to `request.user`
- [ ] No secrets, keys or personal data in code, fixtures or logs
- [ ] Migrations are reversible

## Notes for the reviewer
<!-- Trade-offs, follow-ups, anything you want a second opinion on. -->
