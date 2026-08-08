from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache

from apps.companies.models import Company

from .forms import OpenAIKeyForm, SignUpForm
from .models import UserProfile


@never_cache
def healthz(request):
    """Lightweight liveness/readiness probe for the load balancer and monitors."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception as exc:  # pragma: no cover - defensive
        return JsonResponse({"status": "error", "database": str(exc)}, status=503)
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


@login_required
def account_settings(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if request.method == "POST":
        form = OpenAIKeyForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            return redirect("account-settings")
    else:
        form = OpenAIKeyForm(instance=profile)

    return render(request, "account/settings.html", {"form": form})
