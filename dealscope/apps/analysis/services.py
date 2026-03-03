from collections.abc import Iterable

from apps.companies.models import Company

from .models import Competitor


def replace_company_competitors(company: Company, competitors: Iterable[dict[str, str]]) -> None:
    Competitor.objects.filter(company=company).delete()
    for competitor in competitors:
        Competitor.objects.create(
            company=company,
            name=(competitor.get("name") or "Unknown Competitor")[:255],
            website=competitor.get("website", ""),
            reason=competitor.get("reason", ""),
        )
