from django.shortcuts import render

from apps.companies.models import Company


def home(request):
    companies = Company.objects.all().order_by("-created_at")[:20]
    return render(request, "index.html", {"companies": companies})
