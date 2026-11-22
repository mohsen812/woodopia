from datetime import timedelta

from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone

from operations.models import UserPresence
from organizations.models import Organization
from projects.models import Project
from tenders.models import Tender

from feenet_content.forms import HomepageStatsForm
from feenet_content.models import ContentRevision, MediaAsset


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

    hero_defaults = {
        "kicker": "THE MAKING ECOSYSTEM",
        "heading_first": "ساخت محصول",
        "heading_second": "از ایده تا واقعیت",
        "description": "از یک ایده ساده تا یک محصول واقعی، FEE مسیر ساخت را برای شما ساده، شفاف و قابل اجرا می‌کند.",
        "primary_label": "شروع کنید",
        "primary_url": "/workspace/",
        "secondary_label": "اینجا کجاست؟",
        "secondary_url": "#about",
        "image_asset_id": None,
        "image_alt": "نمونه محصول طراحی‌شده در FEE",
    }

    published_hero = ContentRevision.objects.filter(
        section__section_key="hero",
        section__is_enabled=True,
        section__is_published=True,
        is_published=True,
    ).order_by("-revision_number").first()

    hero_content = dict(hero_defaults)
    if published_hero and isinstance(published_hero.content, dict):
        hero_content.update(published_hero.content)

    hero_image_url = ""
    image_asset_id = hero_content.get("image_asset_id")
    if image_asset_id:
        hero_image_asset = MediaAsset.objects.filter(
            pk=image_asset_id
        ).first()
        if hero_image_asset and hero_image_asset.file:
            try:
                hero_image_url = hero_image_asset.file.url
            except (ValueError, OSError):
                hero_image_url = ""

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
        "hero_kicker": hero_content["kicker"],
        "hero_heading_first": hero_content["heading_first"],
        "hero_heading_second": hero_content["heading_second"],
        "hero_description": hero_content["description"],
        "hero_primary_label": hero_content["primary_label"],
        "hero_primary_url": hero_content["primary_url"],
        "hero_secondary_label": hero_content["secondary_label"],
        "hero_secondary_url": hero_content["secondary_url"],
        "hero_image_url": hero_image_url,
        "hero_image_alt": hero_content["image_alt"],
    }

    return render(request, "home/index.html", context)
