import hashlib

from django.db import models

from apps.companies.models import Company


def build_signal_fingerprint(source: str, kind: str, title: str) -> str:
    raw = f"{source}:{kind}:{title.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Signal(models.Model):
    """A time-stamped buyer-intent signal detected for a company.

    Signals are collected periodically (and on ingest) from external sources
    such as careers pages, homepage changes, and tech-stack diffs. They feed the
    buyer-readiness score so that fresh movement — not just static profile data —
    drives the intent and change dimensions.
    """

    class Source(models.TextChoices):
        JOBS = "jobs", "Job Postings"
        NEWS = "news", "News & Funding"
        TECH = "tech", "Tech Stack Change"
        WEBSITE = "website", "Website Change"

    class Kind(models.TextChoices):
        HIRING = "hiring", "Hiring"
        FUNDING = "funding", "Funding"
        LEADERSHIP = "leadership", "Leadership Change"
        PRODUCT_LAUNCH = "product_launch", "Product Launch"
        EXPANSION = "expansion", "Expansion"
        TECH_ADOPTION = "tech_adoption", "Tech Adoption"
        OTHER = "other", "Other"

    # Which readiness dimension a signal kind contributes to.
    INTENT_KINDS = {Kind.HIRING, Kind.FUNDING, Kind.EXPANSION, Kind.PRODUCT_LAUNCH}
    CHANGE_KINDS = {Kind.LEADERSHIP, Kind.TECH_ADOPTION, Kind.OTHER}

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="signals")
    source = models.CharField(max_length=20, choices=Source.choices)
    kind = models.CharField(max_length=30, choices=Kind.choices, default=Kind.OTHER)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    url = models.URLField(blank=True)
    weight = models.PositiveSmallIntegerField(default=3)  # impact 1-10
    payload = models.JSONField(default=dict, blank=True)
    fingerprint = models.CharField(max_length=64, db_index=True)
    detected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-detected_at"]
        constraints = [
            models.UniqueConstraint(fields=["company", "fingerprint"], name="unique_company_signal_fingerprint"),
        ]

    def __str__(self) -> str:
        return f"[{self.get_kind_display()}] {self.title} ({self.company.name})"

    def save(self, *args, **kwargs):
        if not self.fingerprint:
            self.fingerprint = build_signal_fingerprint(self.source, self.kind, self.title)
        super().save(*args, **kwargs)
