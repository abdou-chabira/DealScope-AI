from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from .models import OutreachMessage
from .serializers import OutreachMessageSerializer


class CompanyOutreachListAPIView(generics.ListAPIView):
    serializer_class = OutreachMessageSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        company_id = self.kwargs["company_id"]
        queryset = OutreachMessage.objects.filter(company_id=company_id, company__owner=self.request.user)
        persona = (self.request.query_params.get("persona") or "").strip()
        if persona:
            queryset = queryset.filter(persona_type=persona)
        return queryset
