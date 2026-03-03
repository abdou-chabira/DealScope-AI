from celery import shared_task
from django.db import transaction

from apps.analysis.models import Competitor
from apps.common.services.ai import (
    detect_competitors,
    generate_company_summary,
    generate_outreach_messages,
    generate_sales_insights,
)
from apps.common.services.scraper import scrape_company_profile
from apps.insights.models import CompanyInsight
from apps.outreach.models import OutreachMessage

from .models import Company


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_kwargs={"max_retries": 2})
def run_company_pipeline(self, company_id: int) -> None:
    company = Company.objects.get(id=company_id)
    company.status = Company.ProcessingStatus.PROCESSING
    company.last_error = ""
    company.save(update_fields=["status", "last_error", "updated_at"])

    try:
        profile = scrape_company_profile(company.url)

        company.name = profile["name"] or company.name
        company.description = profile["description"]
        company.industry = profile["industry"]
        company.tech_stack = profile["tech_stack"]
        company.save(update_fields=["name", "description", "industry", "tech_stack", "updated_at"])

        summary_data = generate_company_summary(company.name, company.description, company.industry)
        sales_data = generate_sales_insights(company.name, company.description, company.industry)
        competitor_data = detect_competitors(company.name, company.description)

        with transaction.atomic():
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

            Competitor.objects.filter(company=company).delete()
            for competitor in competitor_data:
                Competitor.objects.create(
                    company=company,
                    name=competitor.get("name", "Unknown Competitor")[:255],
                    website=competitor.get("website", ""),
                    reason=competitor.get("reason", ""),
                )

            OutreachMessage.objects.filter(company=company).delete()
            outreach_messages = generate_outreach_messages(
                company.name,
                insight.summary,
                insight.pain_points,
            )
            for message in outreach_messages:
                OutreachMessage.objects.create(
                    company=company,
                    message_type=message.get("message_type", OutreachMessage.MessageType.COLD_EMAIL),
                    subject=message.get("subject", "")[:255],
                    body=message.get("body", ""),
                )

        company.status = Company.ProcessingStatus.COMPLETED
        company.save(update_fields=["status", "updated_at"])

    except Exception as exc:
        company.status = Company.ProcessingStatus.FAILED
        company.last_error = str(exc)
        company.save(update_fields=["status", "last_error", "updated_at"])
        raise
