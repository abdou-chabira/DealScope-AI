from django.db import migrations

# Frozen copy of apps.companies.models.MSG_PIPELINE_FAILED (migrations must not import app code).
MSG_PIPELINE_FAILED = "Analysis failed because of an internal error. Try again later."


def scrub_last_error(apps, schema_editor):
    """Old rows may hold scraped or internal text (str(exc)); replace it with the generic message."""
    Company = apps.get_model("companies", "Company")
    Company.objects.exclude(last_error="").update(last_error=MSG_PIPELINE_FAILED)


class Migration(migrations.Migration):
    dependencies = [
        ("companies", "0003_remove_company_organization"),
    ]

    operations = [
        # Irreversible by design: the original text is dropped on purpose, so the reverse is a no-op.
        migrations.RunPython(scrub_last_error, migrations.RunPython.noop),
    ]
