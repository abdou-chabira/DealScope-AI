from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Company
from .serializers import CompanyCreateSerializer, CompanyDetailSerializer
from .services import get_or_create_company_from_url
from .tasks import run_company_pipeline


class CompanyCreateAPIView(APIView):
    def post(self, request):
        serializer = CompanyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company, created = get_or_create_company_from_url(serializer.validated_data["url"])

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


class CompanyReprocessAPIView(APIView):
    def post(self, request, pk: int):
        company = Company.objects.get(pk=pk)
        company.status = Company.ProcessingStatus.PENDING
        company.last_error = ""
        company.save(update_fields=["status", "last_error", "updated_at"])
        run_company_pipeline.delay(company.id)

        return Response(
            {
                "company_id": company.id,
                "status": company.status,
                "message": "Reprocessing started.",
            },
            status=status.HTTP_202_ACCEPTED,
        )
