from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("django.contrib.auth.urls")),
    path("api/", include("apps.companies.urls")),
    path("api/", include("apps.analysis.urls")),
    path("api/", include("apps.insights.urls")),
    path("api/", include("apps.signals.urls")),
    path("api/", include("apps.outreach.urls")),
    path("", include("apps.common.urls")),
]
