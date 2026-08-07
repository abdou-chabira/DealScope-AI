from rest_framework import serializers

from .models import Signal


class SignalSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True)
    source_display = serializers.CharField(source="get_source_display", read_only=True)
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = Signal
        fields = [
            "id",
            "company",
            "company_name",
            "source",
            "source_display",
            "kind",
            "kind_display",
            "title",
            "description",
            "url",
            "weight",
            "payload",
            "detected_at",
        ]
