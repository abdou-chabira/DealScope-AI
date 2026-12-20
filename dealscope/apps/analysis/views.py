from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.companies.models import Company

from .models import Competitor, CompetitorChange, CompetitorSnapshot
from .serializers import (
    CompetitorChangeSerializer,
    CompetitorSerializer,
    CompetitorSnapshotSerializer,
)
from .tasks import track_competitor_changes_for_company


class CompanyCompetitorListAPIView(generics.ListAPIView):
    serializer_class = CompetitorSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        company_id = self.kwargs["company_id"]
        return Competitor.objects.filter(company_id=company_id, company__owner=self.request.user).order_by("name")


class CompanyCompetitorChangeListAPIView(generics.ListAPIView):
    """Timeline of detected competitor changes for a company."""

    serializer_class = CompetitorChangeSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        company_id = self.kwargs["company_id"]
        return (
            CompetitorChange.objects.filter(
                competitor__company_id=company_id,
                competitor__company__owner=self.request.user,
            )
            .select_related("competitor")
            .order_by("-detected_at")
        )


class CompetitorSnapshotListAPIView(generics.ListAPIView):
    """Historical snapshots for a single competitor."""

    serializer_class = CompetitorSnapshotSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        competitor_id = self.kwargs["competitor_id"]
        return CompetitorSnapshot.objects.filter(
            competitor_id=competitor_id,
            competitor__company__owner=self.request.user,
        ).order_by("-captured_at")


class CompanyCompetitorTrackAPIView(APIView):
    """Trigger an on-demand competitor-tracking run for one company."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ai_refresh"

    def post(self, request, company_id: int):
        company = get_object_or_404(Company, pk=company_id, owner=request.user)
        track_competitor_changes_for_company.delay(company.id)
        return Response(
            {"company_id": company.id, "message": "Competitor tracking started."},
            status=status.HTTP_202_ACCEPTED,
        )
