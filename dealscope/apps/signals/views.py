from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.companies.models import Company

from .models import Signal
from .serializers import SignalSerializer
from .tasks import collect_signals_for_company_task


class SignalFeedAPIView(generics.ListAPIView):
    """Recent signals across all of the user's companies (activity feed)."""

    serializer_class = SignalSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = Signal.objects.filter(company__owner=self.request.user).select_related("company")

        source = (self.request.query_params.get("source") or "").strip().lower()
        kind = (self.request.query_params.get("kind") or "").strip().lower()
        if source:
            queryset = queryset.filter(source=source)
        if kind:
            queryset = queryset.filter(kind=kind)
        return queryset.order_by("-detected_at")


class CompanySignalListAPIView(generics.ListAPIView):
    serializer_class = SignalSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        company_id = self.kwargs["company_id"]
        return (
            Signal.objects.filter(company_id=company_id, company__owner=self.request.user)
            .select_related("company")
            .order_by("-detected_at")
        )


class CompanySignalCollectAPIView(APIView):
    """Trigger an on-demand signal collection run for one company."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ai_refresh"

    def post(self, request, company_id: int):
        company = get_object_or_404(Company, pk=company_id, owner=request.user)
        collect_signals_for_company_task.delay(company.id)
        return Response(
            {"company_id": company.id, "message": "Signal collection started."},
            status=status.HTTP_202_ACCEPTED,
        )
