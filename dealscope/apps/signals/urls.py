from django.urls import path

from .views import CompanySignalCollectAPIView, CompanySignalListAPIView, SignalFeedAPIView

urlpatterns = [
    path("signals/", SignalFeedAPIView.as_view(), name="signal-feed"),
    path("companies/<int:company_id>/signals/", CompanySignalListAPIView.as_view(), name="company-signals"),
    path(
        "companies/<int:company_id>/signals/collect/",
        CompanySignalCollectAPIView.as_view(),
        name="company-signals-collect",
    ),
]
