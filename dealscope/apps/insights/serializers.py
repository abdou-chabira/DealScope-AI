from rest_framework import serializers

from .models import BuyerReadinessScore, CompanyInsight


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


class CompanyInsightSerializer(serializers.ModelSerializer):
    readiness_score = BuyerReadinessScoreSerializer(source="company.readiness_score", read_only=True)

    class Meta:
        model = CompanyInsight
        fields = [
            "id",
            "company",
            "summary",
            "target_audience",
            "revenue_model",
            "strengths",
            "pain_points",
            "likely_objections",
            "budget_tier",
            "buying_signals",
            "readiness_score",
            "generated_at",
        ]
