from django.db import models

from apps.companies.models import Company


class OutreachMessage(models.Model):
    class PersonaType(models.TextChoices):
        CEO = "ceo", "CEO"
        VP_SALES = "vp_sales", "VP Sales"
        REVOPS = "revops", "RevOps"

    class MessageType(models.TextChoices):
        COLD_EMAIL = "cold_email", "Cold Email"
        LINKEDIN = "linkedin", "LinkedIn"
        FOLLOW_UP = "follow_up", "Follow Up"

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="outreach_messages")
    persona_type = models.CharField(max_length=30, choices=PersonaType.choices, default=PersonaType.VP_SALES)
    message_type = models.CharField(max_length=30, choices=MessageType.choices)
    subject = models.CharField(max_length=255, blank=True)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.company.name} - {self.persona_type} - {self.message_type}"
