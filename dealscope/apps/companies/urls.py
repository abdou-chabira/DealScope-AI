from django.urls import path

from .views import CompanyCreateAPIView, CompanyDetailAPIView, CompanyListAPIView

urlpatterns = [
    path("companies/ingest/", CompanyCreateAPIView.as_view(), name="company-ingest"),
    path("companies/", CompanyListAPIView.as_view(), name="company-list"),
    path("companies/<int:pk>/", CompanyDetailAPIView.as_view(), name="company-detail"),
]
