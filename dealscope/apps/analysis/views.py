from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from .models import Competitor
from .serializers import CompetitorSerializer


class CompanyCompetitorListAPIView(generics.ListAPIView):
    serializer_class = CompetitorSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        company_id = self.kwargs["company_id"]
        return Competitor.objects.filter(company_id=company_id, company__owner=self.request.user).order_by("name")
