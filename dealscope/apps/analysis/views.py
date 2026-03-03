from rest_framework import generics

from .models import Competitor
from .serializers import CompetitorSerializer


class CompanyCompetitorListAPIView(generics.ListAPIView):
    serializer_class = CompetitorSerializer

    def get_queryset(self):
        company_id = self.kwargs["company_id"]
        return Competitor.objects.filter(company_id=company_id).order_by("name")
