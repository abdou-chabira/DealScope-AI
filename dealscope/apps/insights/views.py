from rest_framework import generics

from .models import CompanyInsight
from .serializers import CompanyInsightSerializer


class CompanyInsightListAPIView(generics.ListAPIView):
    queryset = CompanyInsight.objects.select_related("company").order_by("-generated_at")
    serializer_class = CompanyInsightSerializer


class CompanyInsightByCompanyAPIView(generics.RetrieveAPIView):
    serializer_class = CompanyInsightSerializer
    lookup_field = "company_id"
    lookup_url_kwarg = "company_id"
    queryset = CompanyInsight.objects.select_related("company")
