from urllib.parse import urlparse

from rest_framework import serializers

from apps.analysis.serializers import CompetitorSerializer
from apps.insights.models import CompanyInsight
from apps.outreach.serializers import OutreachMessageSerializer

from .models import Company


class CompanyCreateSerializer(serializers.Serializer):
    url = serializers.URLField()

    def validate_url(self, value: str) -> str:
        parsed = urlparse(value)
        if not parsed.scheme or not parsed.netloc:
            raise serializers.ValidationError("Enter a valid URL.")
        return value.rstrip("/")


class CompanyInsightSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanyInsight
        fields = [
            "summary",
            "target_audience",
            "revenue_model",
            "strengths",
            "pain_points",
            "likely_objections",
            "budget_tier",
            "buying_signals",
            "generated_at",
        ]


class CompanyDetailSerializer(serializers.ModelSerializer):
    insight = CompanyInsightSerializer(read_only=True)
    competitors = CompetitorSerializer(many=True, read_only=True)
    outreach_messages = OutreachMessageSerializer(many=True, read_only=True)

    class Meta:
        model = Company
        fields = [
            "id",
            "name",
            "url",
            "description",
            "industry",
            "tech_stack",
            "status",
            "last_error",
            "created_at",
            "updated_at",
            "insight",
            "competitors",
            "outreach_messages",
        ]
