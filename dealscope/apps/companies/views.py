from urllib.parse import urlparse

from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Company
from .serializers import CompanyCreateSerializer, CompanyDetailSerializer
from .tasks import run_company_pipeline


class CompanyCreateAPIView(APIView):
    def post(self, request):
        serializer = CompanyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        url = serializer.validated_data["url"]
        parsed = urlparse(url)
        default_name = parsed.netloc.replace("www.", "")

        company, created = Company.objects.get_or_create(
            url=url,
            defaults={"name": default_name, "status": Company.ProcessingStatus.PENDING},
        )

        if created or company.status in {
            Company.ProcessingStatus.FAILED,
            Company.ProcessingStatus.PENDING,
        }:
            company.status = Company.ProcessingStatus.PENDING
            company.last_error = ""
            company.save(update_fields=["status", "last_error", "updated_at"])
            run_company_pipeline.delay(company.id)

        return Response(
            {
                "company_id": company.id,
                "status": company.status,
                "message": "Processing started.",
            },
            status=status.HTTP_202_ACCEPTED,
        )


class CompanyDetailAPIView(generics.RetrieveAPIView):
    queryset = Company.objects.all()
    serializer_class = CompanyDetailSerializer


class CompanyListAPIView(generics.ListAPIView):
    queryset = Company.objects.all().order_by("-created_at")
    serializer_class = CompanyDetailSerializer
