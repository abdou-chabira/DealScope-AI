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
