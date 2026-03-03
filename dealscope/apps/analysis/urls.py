from django.urls import path

from .views import CompanyCompetitorListAPIView

urlpatterns = [
    path("companies/<int:company_id>/competitors/", CompanyCompetitorListAPIView.as_view(), name="company-competitors"),
]
