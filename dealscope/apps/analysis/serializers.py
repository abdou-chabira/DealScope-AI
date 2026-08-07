from rest_framework import serializers

from .models import Competitor, CompetitorChange, CompetitorSnapshot


class CompetitorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Competitor
        fields = ["id", "name", "website", "reason"]


class CompetitorSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompetitorSnapshot
        fields = [
            "id",
            "competitor",
            "headline",
            "meta_description",
            "pricing_summary",
            "tech_stack",
            "captured_at",
        ]


class CompetitorChangeSerializer(serializers.ModelSerializer):
    competitor_name = serializers.CharField(source="competitor.name", read_only=True)
    change_type_display = serializers.CharField(source="get_change_type_display", read_only=True)

    class Meta:
        model = CompetitorChange
        fields = [
            "id",
            "competitor",
            "competitor_name",
            "change_type",
            "change_type_display",
            "summary",
            "old_value",
            "new_value",
            "detected_at",
        ]
