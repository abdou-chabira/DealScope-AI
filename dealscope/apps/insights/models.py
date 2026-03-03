from django.db import models

from apps.companies.models import Company


class CompanyInsight(models.Model):
    company = models.OneToOneField(Company, on_delete=models.CASCADE, related_name="insight")
    summary = models.TextField(blank=True)
    target_audience = models.TextField(blank=True)
    revenue_model = models.TextField(blank=True)
    strengths = models.JSONField(default=list, blank=True)
    pain_points = models.JSONField(default=list, blank=True)
    likely_objections = models.JSONField(default=list, blank=True)
    budget_tier = models.CharField(max_length=100, blank=True)
    buying_signals = models.JSONField(default=list, blank=True)
    generated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Insight: {self.company.name}"
