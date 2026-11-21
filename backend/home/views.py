from datetime import timedelta

from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone

from operations.models import UserPresence
from organizations.models import Organization
from projects.models import Project
from tenders.models import Tender

from feenet_content.forms import HomepageStatsForm
from feenet_content.models import ContentRevision


def home_page(request):
    online_cutoff = timezone.now() - timedelta(minutes=5)

    online_workshops_count = Organization.objects.filter(
        organization_type="workshop",
        status="active",
        is_tender_available=True,
    ).filter(
        Q(tender_participations__response_status="accepted")
        | Q(tender_bids__status__in=("submitted", "under_review", "selected"))
    ).distinct().count()

    published_stats = ContentRevision.objects.filter(
        section__section_key="homepage_stats",
        section__is_enabled=True,
        section__is_published=True,
        is_published=True,
    ).order_by("-revision_number").first()

    homepage_stats = {
        "project_count": 1248,
        "designer_count": 2,
    }

    if published_stats and isinstance(published_stats.content, dict):
        stats_form = HomepageStatsForm(data=published_stats.content)
        if stats_form.is_valid():
            homepage_stats = stats_form.cleaned_data

    context = {
        "project_count": homepage_stats["project_count"],
        "online_workshops_count": online_workshops_count,
        "designer_count": homepage_stats["designer_count"],
        "open_tenders_count": Tender.objects.filter(status="open").count(),
        "consulting_projects_count": Project.objects.filter(status="consulting").count(),
        "online_users_count": UserPresence.objects.filter(
            last_seen__gte=online_cutoff,
            user__is_active=True,
        ).count(),
    }

    return render(request, "home/index.html", context)
