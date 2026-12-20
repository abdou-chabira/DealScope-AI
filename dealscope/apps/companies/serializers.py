from urllib.parse import urlparse

from rest_framework import serializers

from apps.analysis.serializers import CompetitorSerializer
from apps.common.services.safe_fetch import UnsafeURLError, check_url_syntax
from apps.insights.models import BuyerReadinessScore, CompanyInsight
from apps.outreach.serializers import OutreachMessageSerializer

from .models import Company


class CompanyCreateSerializer(serializers.Serializer):
    url = serializers.URLField()

    def validate_url(self, value: str) -> str:
        parsed = urlparse(value)
        if not parsed.scheme or not parsed.netloc:
            raise serializers.ValidationError("Enter a valid URL.")
        try:
            check_url_syntax(value)
        except UnsafeURLError as exc:
            raise serializers.ValidationError(str(exc)) from exc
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


class BuyerReadinessScoreSerializer(serializers.ModelSerializer):
    daily_trend_label = serializers.SerializerMethodField()
    weekly_trend_label = serializers.SerializerMethodField()

    def get_daily_trend_label(self, obj: BuyerReadinessScore) -> str:
        if obj.daily_delta is None:
            return "unknown"
        if obj.daily_delta > 0:
            return "up"
        if obj.daily_delta < 0:
            return "down"
        return "flat"

    def get_weekly_trend_label(self, obj: BuyerReadinessScore) -> str:
        if obj.weekly_delta is None:
            return "unknown"
        if obj.weekly_delta > 0:
            return "up"
        if obj.weekly_delta < 0:
            return "down"
        return "flat"

    class Meta:
        model = BuyerReadinessScore
        fields = [
            "score",
            "fit_score",
            "intent_score",
            "change_score",
            "pain_score",
            "daily_delta",
            "daily_trend_label",
            "weekly_delta",
            "weekly_trend_label",
            "readiness_band",
            "factors",
            "explanation",
            "updated_at",
        ]


class CompanyDetailSerializer(serializers.ModelSerializer):
    insight = CompanyInsightSerializer(read_only=True)
    readiness_score = BuyerReadinessScoreSerializer(read_only=True)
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
            "readiness_score",
            "competitors",
            "outreach_messages",
        ]
