import logging

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from apps.companies.models import Company

from .crypto import SecretDecryptionError
from .forms import AccountSettingsForm, SignUpForm
from .models import UserProfile
from .services.credentials import update_ai_settings

logger = logging.getLogger(__name__)


@never_cache
def healthz(request):
    """Lightweight liveness/readiness probe for the load balancer and monitors."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        logger.exception("Health check: database probe failed")
        return JsonResponse({"status": "error"}, status=503)
    return JsonResponse({"status": "ok"})


def home(request):
    companies = (
        Company.objects.filter(owner=request.user).select_related("readiness_score").order_by("-created_at")[:20]
        if request.user.is_authenticated
        else []
    )
    return render(request, "index.html", {"companies": companies})


def signup(request):
    if request.user.is_authenticated:
        return redirect("home")

    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect("home")
    else:
        form = SignUpForm()

    return render(request, "registration/signup.html", {"form": form})


def _key_state(profile: UserProfile) -> tuple[str, str]:
    """Return (key_state, key_hint) for the persisted key; the hint is only the last 4 characters."""
    if not profile.has_openai_api_key:
        return "none", ""
    try:
        return "saved", "\u2026" + profile.get_openai_api_key()[-4:]
    except SecretDecryptionError:
        return "unreadable", ""


@sensitive_post_parameters("openai_api_key")
@login_required
@never_cache
def account_settings(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if request.method == "POST":
        form = AccountSettingsForm(request.POST)
        if form.is_valid():
            message = update_ai_settings(
                profile,
                enabled=form.cleaned_data["openai_integration_enabled"],
                new_api_key=form.cleaned_data["openai_api_key"],
                remove_api_key=form.cleaned_data["remove_openai_api_key"],
            )
            messages.success(request, message)
            return redirect("account-settings")
    else:
        form = AccountSettingsForm(initial={"openai_integration_enabled": profile.openai_integration_enabled})

    key_state, key_hint = _key_state(profile)
    context = {
        "form": form,
        "key_state": key_state,
        "key_hint": key_hint,
        "integration_enabled": profile.openai_integration_enabled,
    }
    return render(request, "account/settings.html", context)
