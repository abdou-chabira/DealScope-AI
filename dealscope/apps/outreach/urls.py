from django.urls import path

from .views import CompanyOutreachListAPIView

urlpatterns = [
    path("companies/<int:company_id>/outreach/", CompanyOutreachListAPIView.as_view(), name="company-outreach"),
]
