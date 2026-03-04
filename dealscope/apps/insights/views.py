from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from .models import CompanyInsight
from .serializers import CompanyInsightSerializer


class CompanyInsightListAPIView(generics.ListAPIView):
    serializer_class = CompanyInsightSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return CompanyInsight.objects.select_related("company").filter(company__owner=self.request.user).order_by("-generated_at")


class CompanyInsightByCompanyAPIView(generics.RetrieveAPIView):
    serializer_class = CompanyInsightSerializer
    lookup_field = "company_id"
    lookup_url_kwarg = "company_id"
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return CompanyInsight.objects.select_related("company").filter(company__owner=self.request.user)
