from rest_framework import generics

from .models import OutreachMessage
from .serializers import OutreachMessageSerializer


class CompanyOutreachListAPIView(generics.ListAPIView):
    serializer_class = OutreachMessageSerializer

    def get_queryset(self):
        company_id = self.kwargs["company_id"]
        return OutreachMessage.objects.filter(company_id=company_id)
