from django.urls import path

from .views import (
    BuyerReadinessByCompanyAPIView,
    BuyerReadinessListAPIView,
    CompanyInsightByCompanyAPIView,
    CompanyInsightListAPIView,
)

urlpatterns = [
    path("insights/", CompanyInsightListAPIView.as_view(), name="insight-list"),
    path("companies/<int:company_id>/insight/", CompanyInsightByCompanyAPIView.as_view(), name="company-insight"),
    path("readiness/", BuyerReadinessListAPIView.as_view(), name="readiness-list"),
    path("companies/<int:company_id>/readiness/", BuyerReadinessByCompanyAPIView.as_view(), name="company-readiness"),
]
