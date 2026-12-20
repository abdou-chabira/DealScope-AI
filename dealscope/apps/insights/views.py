from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from .models import BuyerReadinessScore, CompanyInsight
from .serializers import BuyerReadinessScoreSerializer, CompanyInsightSerializer


class CompanyInsightListAPIView(generics.ListAPIView):
    serializer_class = CompanyInsightSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            CompanyInsight.objects.select_related("company")
            .filter(company__owner=self.request.user)
            .order_by("-generated_at")
        )


class CompanyInsightByCompanyAPIView(generics.RetrieveAPIView):
    serializer_class = CompanyInsightSerializer
    lookup_field = "company_id"
    lookup_url_kwarg = "company_id"
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return CompanyInsight.objects.select_related("company").filter(company__owner=self.request.user)


class BuyerReadinessListAPIView(generics.ListAPIView):
    serializer_class = BuyerReadinessScoreSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = BuyerReadinessScore.objects.select_related("company").filter(company__owner=self.request.user)

        min_score = self.request.query_params.get("min_score")
        max_score = self.request.query_params.get("max_score")
        readiness_band = (self.request.query_params.get("readiness_band") or "").strip().lower()

        if min_score and min_score.isdigit():
            queryset = queryset.filter(score__gte=int(min_score))
        if max_score and max_score.isdigit():
            queryset = queryset.filter(score__lte=int(max_score))
        if readiness_band:
            queryset = queryset.filter(readiness_band=readiness_band)

        return queryset


class BuyerReadinessByCompanyAPIView(generics.RetrieveAPIView):
    serializer_class = BuyerReadinessScoreSerializer
    lookup_field = "company_id"
    lookup_url_kwarg = "company_id"
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return BuyerReadinessScore.objects.select_related("company").filter(company__owner=self.request.user)
