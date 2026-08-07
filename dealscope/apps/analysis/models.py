from django.db import models

from apps.companies.models import Company


class Competitor(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="competitors")
    name = models.CharField(max_length=255)
    website = models.URLField(blank=True)
    reason = models.TextField(blank=True)

    class Meta:
        unique_together = ("company", "name")

    def __str__(self) -> str:
        return f"{self.name} vs {self.company.name}"


class CompetitorSnapshot(models.Model):
    """A point-in-time capture of a competitor's public site.

    Snapshots are taken periodically; consecutive snapshots are diffed to produce
    ``CompetitorChange`` records, giving the "tracker over time" behaviour.
    """

    competitor = models.ForeignKey(Competitor, on_delete=models.CASCADE, related_name="snapshots")
    headline = models.CharField(max_length=255, blank=True)
    meta_description = models.TextField(blank=True)
    pricing_summary = models.TextField(blank=True)
    tech_stack = models.JSONField(default=list, blank=True)
    content_hash = models.CharField(max_length=64, db_index=True)
    captured_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-captured_at"]

    def __str__(self) -> str:
        return f"Snapshot: {self.competitor.name} @ {self.captured_at:%Y-%m-%d}"


class CompetitorChange(models.Model):
    """A detected difference between two consecutive competitor snapshots."""

    class ChangeType(models.TextChoices):
        HEADLINE = "headline", "Headline / Positioning"
        MESSAGING = "messaging", "Messaging"
        PRICING = "pricing", "Pricing"
        TECH = "tech", "Tech Stack"
        FIRST_SEEN = "first_seen", "First Tracked"

    competitor = models.ForeignKey(Competitor, on_delete=models.CASCADE, related_name="changes")
    change_type = models.CharField(max_length=20, choices=ChangeType.choices)
    summary = models.TextField()
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    detected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-detected_at"]

    def __str__(self) -> str:
        return f"{self.get_change_type_display()} change: {self.competitor.name}"
