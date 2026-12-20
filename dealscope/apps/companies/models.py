from django.contrib.auth import get_user_model
from django.db import models

User = get_user_model()

# The only strings ever stored in Company.last_error (never raw exception text).
MSG_FETCH_FAILED = "We couldn't fetch this website. Check that the URL is correct and the site is publicly reachable."
MSG_UNSUPPORTED_PAGE = "This page is too large or isn't a web page we can analyze."
MSG_PIPELINE_FAILED = "Analysis failed because of an internal error. Try again later."


class Company(models.Model):
    class ProcessingStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="companies", null=True, blank=True)
    name = models.CharField(max_length=255)
    url = models.URLField()
    description = models.TextField(blank=True)
    industry = models.CharField(max_length=255, blank=True)
    tech_stack = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=20, choices=ProcessingStatus.choices, default=ProcessingStatus.PENDING)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "url"], name="unique_company_url_per_owner"),
        ]

    def __str__(self) -> str:
        return self.name
