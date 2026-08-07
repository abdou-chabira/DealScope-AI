from django.urls import path

from .views import (
    CompanyCompetitorChangeListAPIView,
    CompanyCompetitorListAPIView,
    CompanyCompetitorTrackAPIView,
    CompetitorSnapshotListAPIView,
)

urlpatterns = [
    path("companies/<int:company_id>/competitors/", CompanyCompetitorListAPIView.as_view(), name="company-competitors"),
    path(
        "companies/<int:company_id>/competitor-changes/",
        CompanyCompetitorChangeListAPIView.as_view(),
        name="company-competitor-changes",
    ),
    path(
        "companies/<int:company_id>/competitors/track/",
        CompanyCompetitorTrackAPIView.as_view(),
        name="company-competitors-track",
    ),
    path(
        "competitors/<int:competitor_id>/snapshots/",
        CompetitorSnapshotListAPIView.as_view(),
        name="competitor-snapshots",
    ),
]
