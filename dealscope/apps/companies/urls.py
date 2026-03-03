from django.urls import path

from .views import CompanyCreateAPIView, CompanyDetailAPIView, CompanyListAPIView, CompanyReprocessAPIView

urlpatterns = [
    path("companies/ingest/", CompanyCreateAPIView.as_view(), name="company-ingest"),
    path("companies/", CompanyListAPIView.as_view(), name="company-list"),
    path("companies/<int:pk>/", CompanyDetailAPIView.as_view(), name="company-detail"),
    path("companies/<int:pk>/reprocess/", CompanyReprocessAPIView.as_view(), name="company-reprocess"),
]
