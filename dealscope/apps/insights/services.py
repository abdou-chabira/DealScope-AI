from typing import Any

from apps.companies.models import Company

from .models import CompanyInsight


def upsert_company_insight(
    company: Company,
    summary_data: dict[str, Any],
    sales_data: dict[str, Any],
) -> CompanyInsight:
    insight, _ = CompanyInsight.objects.get_or_create(company=company)
    insight.summary = summary_data.get("summary", "")
    insight.target_audience = summary_data.get("target_audience", "")
    insight.revenue_model = summary_data.get("revenue_model", "")
    insight.strengths = summary_data.get("strengths", [])
    insight.pain_points = sales_data.get("pain_points", [])
    insight.likely_objections = sales_data.get("likely_objections", [])
    insight.budget_tier = sales_data.get("budget_tier", "")
    insight.buying_signals = sales_data.get("buying_signals", [])
    insight.save()
    return insight
