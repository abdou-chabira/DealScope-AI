from collections.abc import Iterable

from apps.common.text import clean_text
from apps.companies.models import Company

from .models import OutreachMessage


def replace_outreach_messages(company: Company, messages: Iterable[dict[str, str]]) -> None:
    OutreachMessage.objects.filter(company=company).delete()
    for message in messages:
        persona_type = message.get("persona_type")
        if persona_type not in OutreachMessage.PersonaType.values:
            persona_type = OutreachMessage.PersonaType.VP_SALES
        message_type = message.get("message_type")
        if message_type not in OutreachMessage.MessageType.values:
            message_type = OutreachMessage.MessageType.COLD_EMAIL
        OutreachMessage.objects.create(
            company=company,
            persona_type=persona_type,
            message_type=message_type,
            subject=clean_text(message.get("subject"), 255, single_line=True),
            body=clean_text(message.get("body"), 4000),
        )
