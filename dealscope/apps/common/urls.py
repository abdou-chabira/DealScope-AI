from django.urls import path

from .views import account_settings, home, signup

urlpatterns = [
    path("", home, name="home"),
    path("signup/", signup, name="signup"),
    path("account/settings/", account_settings, name="account-settings"),
]
