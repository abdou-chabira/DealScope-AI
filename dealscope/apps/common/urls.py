from django.urls import path

from .views import account_settings, healthz, home, signup

urlpatterns = [
    path("", home, name="home"),
    path("healthz", healthz, name="healthz"),
    path("signup/", signup, name="signup"),
    path("account/settings/", account_settings, name="account-settings"),
]
