from rest_framework import serializers

from .models import CompanyInsight


class CompanyInsightSerializer(serializers.ModelSerializer):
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
            "generated_at",
        ]
