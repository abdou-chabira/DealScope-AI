from collections.abc import Iterable

from apps.companies.models import Company

from .models import OutreachMessage


def replace_outreach_messages(company: Company, messages: Iterable[dict[str, str]]) -> None:
    OutreachMessage.objects.filter(company=company).delete()
    for message in messages:
        OutreachMessage.objects.create(
            company=company,
            persona_type=message.get("persona_type", OutreachMessage.PersonaType.VP_SALES),
            message_type=message.get("message_type", OutreachMessage.MessageType.COLD_EMAIL),
            subject=(message.get("subject") or "")[:255],
            body=message.get("body", ""),
        )
