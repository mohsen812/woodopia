from datetime import timedelta
import io
import logging

from home.models import StatusProbeResult, StatusIncident
from django.core.management import call_command
from django.db import connection
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.shortcuts import render
from django.utils import timezone

from operations.models import UserPresence
from organizations.models import Organization
from projects.models import Project
from tenders.models import Tender

from feenet_content.forms import HomepageStatsForm
from feenet_content.models import (
    ContentRevision,
    MediaAsset,
    SiteHeaderSettings,
    SiteFooterSettings,
)


def intro_page(request):
    return render(request, "home/intro.html")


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

    # Public header reads only the published snapshot.
    header_defaults = {
        "brand_title": "FEE",
        "logo_asset_id": None,
        "beta_enabled": True,
        "beta_label": "نسخه بتا",
        "login_label": "ورود",
        "login_url": "/accounts/login/",
        "mobile_menu_enabled": True,
        "mobile_menu_label": "باز کردن منو",
        "menu_items": [
            {"title": "خانه", "url": "/", "is_active": True},
            {"title": "اینجا کجاست؟", "url": "#about", "is_active": True},
            {"title": "مشاور", "url": "#consultants", "is_active": True},
            {"title": "کارگاه‌ها", "url": "#workshops", "is_active": True},
            {"title": "طراحان", "url": "#designers", "is_active": True},
            {"title": "ابزارها", "url": "#tools", "is_active": True},
            {"title": "تماس با ما", "url": "#contact", "is_active": True},
        ],
    }

    header_settings = SiteHeaderSettings.objects.filter(
        key="main_header",
        published_revision__isnull=False,
    ).first()

    header_content = dict(header_defaults)
    if header_settings and isinstance(header_settings.published_content, dict):
        header_content.update(header_settings.published_content)

    header_menu_items = header_content.get("menu_items", [])
    if not isinstance(header_menu_items, list):
        header_menu_items = []

    header_menu_items = [
        item for item in header_menu_items
        if isinstance(item, dict)
        and item.get("is_active", True)
        and item.get("title")
        and item.get("url")
    ]

    header_logo_url = ""
    header_logo_id = header_content.get("logo_asset_id")
    if header_logo_id:
        header_logo = MediaAsset.objects.filter(pk=header_logo_id).first()
        if header_logo and header_logo.file:
            try:
                header_logo_url = header_logo.file.url
            except (ValueError, OSError):
                header_logo_url = ""

    # Public footer reads only the published snapshot.
    footer_settings = SiteFooterSettings.objects.filter(
        key="main_footer",
        published_revision__isnull=False,
    ).first()

    footer_content = {}
    footer_is_published = False
    footer_columns = []

    if footer_settings and isinstance(footer_settings.published_content, dict):
        footer_content = footer_settings.published_content
        footer_is_published = True
        raw_columns = footer_content.get("columns", [])
        if isinstance(raw_columns, list):
            footer_columns = sorted(
                [
                    item for item in raw_columns
                    if isinstance(item, dict)
                    and item.get("is_active", True)
                    and item.get("key")
                    and item.get("title")
                ],
                key=lambda item: item.get("sort_order", 0),
            )

    context = {
        "footer_is_published": footer_is_published,
        "footer_content": footer_content,
        "footer_columns": footer_columns,
        "header_brand_title": header_content.get("brand_title") or "FEE",
        "header_logo_url": header_logo_url,
        "header_beta_enabled": bool(header_content.get("beta_enabled")),
        "header_beta_label": header_content.get("beta_label") or "",
        "header_login_label": header_content.get("login_label") or "ورود",
        "header_login_url": header_content.get("login_url") or "/accounts/login/",
        "header_mobile_menu_enabled": bool(
            header_content.get("mobile_menu_enabled", True)
        ),
        "header_mobile_menu_label": (
            header_content.get("mobile_menu_label") or "باز کردن منو"
        ),
        "header_menu_items": header_menu_items,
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



logger = logging.getLogger(__name__)


@require_POST
def run_status_checks_now(request):
    cycle_started_at = timezone.now()
    output = io.StringIO()

    try:
        result = call_command(
            "run_status_checks",
            min_interval=30,
            stdout=output,
            stderr=output,
        )

        if result == "STATUS_CHECK_SKIPPED_LOCKED":
            return JsonResponse(
                {
                    "ok": False,
                    "message": "یک چرخه پایش دیگر در حال اجراست. کمی بعد دوباره تلاش کنید.",
                },
                status=409,
            )

        if result == "STATUS_CHECK_SKIPPED_COOLDOWN":
            return JsonResponse(
                {
                    "ok": False,
                    "message": "به‌تازگی یک چرخه پایش اجرا شده است. کمی بعد دوباره تلاش کنید.",
                },
                status=429,
            )

        if result == "STATUS_CHECK_UNSUPPORTED":
            return JsonResponse(
                {
                    "ok": False,
                    "message": "اجرای بررسی تازه در این محیط پشتیبانی نمی‌شود.",
                },
                status=503,
            )

        cycle_statuses = list(
            StatusProbeResult.objects.filter(
                checked_at__gte=cycle_started_at
            ).values_list("status", flat=True)
        )

        counts = {
            "operational": cycle_statuses.count(StatusProbeResult.STATUS_OPERATIONAL),
            "degraded": cycle_statuses.count(StatusProbeResult.STATUS_DEGRADED),
            "down": cycle_statuses.count(StatusProbeResult.STATUS_DOWN),
            "unknown": cycle_statuses.count(StatusProbeResult.STATUS_UNKNOWN),
        }

        recorded = len(cycle_statuses)
        complete = recorded == 12

        message = (
            "چرخه پایش ثبت شد: {} از ۱۲ بررسی. سالم: {}، اختلال جزئی: {}، "
            "ازکارافتاده: {}، نامشخص: {}."
        ).format(
            recorded,
            counts["operational"],
            counts["degraded"],
            counts["down"],
            counts["unknown"],
        )

        if not complete:
            message += " چرخه ناقص است؛ همه نتایج ثبت نشده‌اند."

        return JsonResponse({
            "ok": True,
            "complete": complete,
            "recorded": recorded,
            "expected": 12,
            "counts": counts,
            "message": message,
        })

    except Exception:
        logger.exception("Manual status check failed")
        return JsonResponse(
            {"ok": False, "message": "اجرای چرخه پایش با خطا مواجه شد."},
            status=500,
        )


def status_page(request):
    service_definitions = [
        ("database", "\u067e\u0627\u06cc\u06af\u0627\u0647 \u062f\u0627\u062f\u0647"),
        ("authentication", "\u0627\u062d\u0631\u0627\u0632 \u0647\u0648\u06cc\u062a"),
        ("customer_panel", "\u067e\u0646\u0644 \u0645\u0634\u062a\u0631\u06cc"),
        ("designer_panel", "\u067e\u0646\u0644 \u0637\u0631\u0627\u062d"),
        ("workshop_panel", "\u067e\u0646\u0644 \u06a9\u0627\u0631\u06af\u0627\u0647"),
        ("consultant_panel", "\u067e\u0646\u0644 \u0645\u0634\u0627\u0648\u0631"),
        ("projects", "\u0645\u062f\u06cc\u0631\u06cc\u062a \u067e\u0631\u0648\u0698\u0647\u200c\u0647\u0627"),
        ("tenders", "\u0645\u0646\u0627\u0642\u0635\u0647\u200c\u0647\u0627"),
        ("chat", "\u06af\u0641\u062a\u200c\u0648\u06af\u0648 \u0648 \u0686\u062a"),
        ("notifications", "\u0627\u0639\u0644\u0627\u0646\u200c\u0647\u0627"),
        ("file_storage", "\u0630\u062e\u06cc\u0631\u0647\u200c\u0633\u0627\u0632\u06cc \u0641\u0627\u06cc\u0644"),
        ("channel_layer", "\u0644\u0627\u06cc\u0647 \u0627\u0631\u062a\u0628\u0627\u0637\u06cc \u062f\u0627\u062e\u0644\u06cc"),
    ]

    latest_results = {}
    open_incidents = []
    data_available = True

    try:
        for service_key, fallback_name in service_definitions:
            result = (
                StatusProbeResult.objects
                .filter(service_key=service_key)
                .order_by("-checked_at")
                .first()
            )
            if result:
                latest_results[service_key] = result

        open_incidents = list(
            StatusIncident.objects.filter(
                resolved_at__isnull=True
            ).order_by("-started_at")[:20]
        )
        database_history = list(
            StatusProbeResult.objects.filter(
                service_key="database"
            ).order_by("-checked_at")[:24]
        )
        database_history.reverse()
    except Exception:
        data_available = False
        database_history = []

    status_labels = {
        StatusProbeResult.STATUS_OPERATIONAL: "\u0639\u0645\u0644\u06cc\u0627\u062a\u06cc",
        StatusProbeResult.STATUS_DEGRADED: "\u0627\u062e\u062a\u0644\u0627\u0644 \u0645\u0642\u0637\u0639\u06cc",
        StatusProbeResult.STATUS_DOWN: "\u062e\u0627\u0645\u0648\u0634",
        StatusProbeResult.STATUS_UNKNOWN: "\u0646\u0627\u0645\u0634\u062e\u0635",
    }

    status_classes = {
        StatusProbeResult.STATUS_OPERATIONAL: "good",
        StatusProbeResult.STATUS_DEGRADED: "degraded",
        StatusProbeResult.STATUS_DOWN: "bad",
        StatusProbeResult.STATUS_UNKNOWN: "waiting",
    }

    modules = []
    for service_key, fallback_name in service_definitions:
        result = latest_results.get(service_key)
        status = result.status if result else StatusProbeResult.STATUS_UNKNOWN

        modules.append({
            "key": service_key,
            "name": result.service_name if result else fallback_name,
            "status": status,
            "status_label": status_labels.get(status, status_labels[StatusProbeResult.STATUS_UNKNOWN]),
            "status_class": status_classes.get(status, "waiting"),
            "latency_ms": result.latency_ms if result else None,
            "checked_at": timezone.localtime(result.checked_at) if result else None,
            "message": result.message if result else "",
        })

    statuses = [module["status"] for module in modules]
    if not data_available or not latest_results:
        overall_status = StatusProbeResult.STATUS_UNKNOWN
    elif StatusProbeResult.STATUS_DOWN in statuses:
        overall_status = StatusProbeResult.STATUS_DOWN
    elif StatusProbeResult.STATUS_DEGRADED in statuses:
        overall_status = StatusProbeResult.STATUS_DEGRADED
    elif all(status == StatusProbeResult.STATUS_OPERATIONAL for status in statuses):
        overall_status = StatusProbeResult.STATUS_OPERATIONAL
    else:
        overall_status = StatusProbeResult.STATUS_UNKNOWN

    overall_messages = {
        StatusProbeResult.STATUS_OPERATIONAL: (
            "\u0647\u0645\u0647 \u0633\u0631\u0648\u06cc\u0633\u200c\u0647\u0627\u06cc \u067e\u0627\u06cc\u0634\u200c\u0634\u062f\u0647 \u0622\u062e\u0631\u06cc\u0646 \u0628\u0627\u0631 \u0639\u0645\u0644\u06cc\u0627\u062a\u06cc \u0628\u0648\u062f\u0647\u200c\u0627\u0646\u062f."
        ),
        StatusProbeResult.STATUS_DEGRADED: (
            "\u0628\u0631\u062e\u06cc \u0633\u0631\u0648\u06cc\u0633\u200c\u0647\u0627 \u0628\u0627 \u0627\u062e\u062a\u0644\u0627\u0644 \u0645\u0648\u0627\u062c\u0647 \u0647\u0633\u062a\u0646\u062f."
        ),
        StatusProbeResult.STATUS_DOWN: (
            "\u062f\u0633\u062a\u200c\u06a9\u0645 \u06cc\u06a9 \u0633\u0631\u0648\u06cc\u0633 \u062f\u0631 \u0622\u062e\u0631\u06cc\u0646 \u067e\u0627\u06cc\u0634 \u0646\u0627\u0645\u0648\u0641\u0642 \u0628\u0648\u062f\u0647 \u0627\u0633\u062a."
        ),
        StatusProbeResult.STATUS_UNKNOWN: (
            "\u062f\u0627\u062f\u0647 \u06a9\u0627\u0641\u06cc \u0628\u0631\u0627\u06cc \u062a\u0623\u06cc\u06cc\u062f \u0633\u0644\u0627\u0645\u062a \u06a9\u0644 \u0633\u0631\u0648\u06cc\u0633\u200c\u0647\u0627 \u0648\u062c\u0648\u062f \u0646\u062f\u0627\u0631\u062f."
        ),
    }

    latest_checked_at = max(
        (result.checked_at for result in latest_results.values()),
        default=None,
    )

    if latest_checked_at:
        latest_checked_at = timezone.localtime(latest_checked_at)

    operational_count = sum(
        1 for module in modules
        if module["status"] == StatusProbeResult.STATUS_OPERATIONAL
    )
    problem_count = sum(
        1 for module in modules
        if module["status"] in (
            StatusProbeResult.STATUS_DEGRADED,
            StatusProbeResult.STATUS_DOWN,
        )
    )
    unknown_count = len(modules) - operational_count - problem_count

    database_result = latest_results.get("database")
    database_ok = bool(
        database_result
        and database_result.status == StatusProbeResult.STATUS_OPERATIONAL
    )

    chart_service_definitions = [
        ("database", "دیتابیس"),
        ("projects", "پروژه‌ها"),
        ("tenders", "مناقصه‌ها"),
        ("chat", "چت"),
        ("file_storage", "فایل‌ها"),
        ("channel_layer", "ارتباط داخلی"),
    ]

    chart_bars = []
    for service_key, label in chart_service_definitions:
        result = latest_results.get(service_key)
        chart_bars.append({
            "key": service_key,
            "label": label,
            "latency": result.latency_ms if result else None,
            "status": result.status if result else "unknown",
        })

    chart_history = [
        {
            "label": timezone.localtime(item.checked_at).strftime("%H:%M"),
            "latency": item.latency_ms,
        }
        for item in database_history
        if item.latency_ms is not None
    ]

    chart_data = {
        "bars": chart_bars,
        "history": chart_history,
    }

    return render(
        request,
        "home/status.html",
        {
            "modules": modules,
            "data_available": data_available,
            "overall_status": overall_status,
            "overall_label": status_labels[overall_status],
            "overall_message": overall_messages[overall_status],
            "overall_class": status_classes[overall_status],
            "overall_ok": overall_status == StatusProbeResult.STATUS_OPERATIONAL,
            "database_ok": database_ok,
            "database_result_found": database_result is not None,
            "chart_data": chart_data,
            "checked_at": latest_checked_at,
            "operational_count": operational_count,
            "problem_count": problem_count,
            "unknown_count": unknown_count,
            "open_incidents": open_incidents,
            "open_incident_count": len(open_incidents),
            "web_request_ok": True,
        },
    )
