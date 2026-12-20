import logging

from django.apps import AppConfig
from django.conf import settings

logger = logging.getLogger(__name__)


class CommonConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.common"

    def ready(self) -> None:
        if settings.CSP_REPORT_ONLY and not settings.DEBUG:
            logger.warning("CSP_REPORT_ONLY is enabled with DEBUG off: the CSP is not enforced. Revert after rollback.")
