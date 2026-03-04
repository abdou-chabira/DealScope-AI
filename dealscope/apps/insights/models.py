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


class BuyerReadinessScore(models.Model):
    class ReadinessBand(models.TextChoices):
        HOT = "hot", "Hot"
        WARM = "warm", "Warm"
        NURTURE = "nurture", "Nurture"
        PARK = "park", "Park"

    company = models.OneToOneField(Company, on_delete=models.CASCADE, related_name="readiness_score")
    score = models.PositiveSmallIntegerField(default=0)
    fit_score = models.PositiveSmallIntegerField(default=0)
    intent_score = models.PositiveSmallIntegerField(default=0)
    change_score = models.PositiveSmallIntegerField(default=0)
    pain_score = models.PositiveSmallIntegerField(default=0)
    daily_delta = models.IntegerField(null=True, blank=True)
    weekly_delta = models.IntegerField(null=True, blank=True)
    readiness_band = models.CharField(max_length=20, choices=ReadinessBand.choices, default=ReadinessBand.PARK)
    factors = models.JSONField(default=dict, blank=True)
    explanation = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-score", "-updated_at"]

    def __str__(self) -> str:
        return f"Readiness: {self.company.name} ({self.score})"


class BuyerReadinessDailyScore(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="readiness_daily_scores")
    date = models.DateField()
    score = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["company", "date"], name="unique_company_readiness_score_per_day"),
        ]

    def __str__(self) -> str:
        return f"Daily Readiness: {self.company.name} {self.date} ({self.score})"
