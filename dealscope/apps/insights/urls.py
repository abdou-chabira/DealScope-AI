from django.urls import path

from .views import CompanyInsightByCompanyAPIView, CompanyInsightListAPIView

urlpatterns = [
    path("insights/", CompanyInsightListAPIView.as_view(), name="insight-list"),
    path("companies/<int:company_id>/insight/", CompanyInsightByCompanyAPIView.as_view(), name="company-insight"),
]
