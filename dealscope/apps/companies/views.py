from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Company
from .serializers import CompanyCreateSerializer, CompanyDetailSerializer
from .services import get_or_create_company_from_url
from .tasks import run_company_pipeline


class CompanyCreateAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CompanyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company, created = get_or_create_company_from_url(serializer.validated_data["url"], request.user)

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
    serializer_class = CompanyDetailSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Company.objects.filter(owner=self.request.user)


class CompanyListAPIView(generics.ListAPIView):
    serializer_class = CompanyDetailSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Company.objects.filter(owner=self.request.user).order_by("-created_at")


class CompanyReprocessAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        company = get_object_or_404(Company, pk=pk, owner=request.user)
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
