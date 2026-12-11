from functools import wraps
import copy
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.db import transaction
from django.core.paginator import Paginator
from django.db.models import Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    ContentPageForm,
    HomepageStatsForm,
    HomepageHeroForm,
    SiteHeaderForm,
    HeaderMenuItemFormSet,
    SiteFooterForm,
    FooterColumnFormSet,
    FooterLinkFormSet,
    MediaAssetMetadataForm,
    MediaAssetUploadForm,
)
from .models import (
    ContentPage,
    ContentRevision,
    HomepageSection,
    MediaAsset,
    NavigationMenu,
    SiteHeaderSettings,
    HeaderRevision,
    SiteFooterSettings,
    FooterRevision,
    PageRevision,
)


STUDIO_GROUP_NAME = "FEENET Studio"


def studio_page_context(extra=None):
    context = {
        "active_workspace_label": "مدیریت محتوای FEENET",
        "workspace_account_url": "/users/account/?next=/studio/",
        "active_section": "pages",
    }
    if extra:
        context.update(extra)
    return context


def studio_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.groups.filter(name=STUDIO_GROUP_NAME).exists():
            raise PermissionDenied
        return view_func(request, *args, **kwargs)
    return wrapper


def create_page_revision(page, user):
    last_revision = PageRevision.objects.filter(
        page=page
    ).aggregate(number=Max("revision_number"))["number"] or 0

    return PageRevision.objects.create(
        page=page,
        revision_number=last_revision + 1,
        title=page.title,
        slug=page.slug,
        summary=page.summary,
        body=page.body,
        html_content=page.html_content,
        css_content=page.css_content,
        js_content=page.js_content,
        status=page.status,
        seo_title=page.seo_title,
        seo_description=page.seo_description,
        created_by=user,
    )


@studio_required
def studio_dashboard(request):
    section_definitions = [
        {
            "key": "header",
            "title": "سربرگ سایت",
            "description": "لوگو، منوی اصلی و لینک‌های دسترسی",
            "icon": "⌘",
            "preview": "navigation",
            "kind": "menu",
            "menu_location": "header",
        },
        {
            "key": "hero",
            "title": "بخش آغازین Hero",
            "description": "عنوان اصلی، توضیحات، تصاویر و دکمه‌های اقدام",
            "icon": "✦",
            "preview": "hero",
            "kind": "section",
        },
        {
            "key": "about_process",
            "title": "درباره FEENET و فرایند",
            "description": "معرفی پلتفرم، تصویر و هشت مرحله فرایند",
            "icon": "◈",
            "preview": "process",
            "kind": "section",
        },
        {
            "key": "projects",
            "title": "پروژه‌های منتخب",
            "description": "کارت پروژه‌ها، مشخصات و اطلاعات نمایشی",
            "icon": "▦",
            "preview": "projects",
            "kind": "section",
        },
        {
            "key": "homepage_stats",
            "title": "آمار صفحه اصلی",
            "description": "شاخص‌ها، انتشار آمار و تاریخچه نسخه‌های مستقل",
            "icon": "▥",
            "preview": "stats",
            "kind": "stats",
        },
        {
            "key": "workshops",
            "title": "کارگاه‌ها",
            "description": "معرفی دستی کارگاه‌ها، تصاویر و مهارت‌ها",
            "icon": "⚒",
            "preview": "workshops",
            "kind": "section",
        },
        {
            "key": "journal",
            "title": "ژورنال و مقالات",
            "description": "مقالات، دسته‌بندی‌ها و لینک مطالب",
            "icon": "▤",
            "preview": "journal",
            "kind": "section",
        },
        {
            "key": "designers",
            "title": "طراحان",
            "description": "کارت معرفی طراحان، تصاویر و نمونه‌کارها",
            "icon": "✧",
            "preview": "designers",
            "kind": "section",
        },
        {
            "key": "tools",
            "title": "ابزارها",
            "description": "عنوان، آیکون و لینک ابزارهای سایت",
            "icon": "⌘",
            "preview": "tools",
            "kind": "section",
        },
        {
            "key": "join",
            "title": "دعوت به همکاری",
            "description": "سه مسیر همکاری و کارت‌های نقش‌ها",
            "icon": "＋",
            "preview": "join",
            "kind": "section",
        },
        {
            "key": "footer",
            "title": "پابرگ سایت",
            "description": "ستون‌های لینک، اطلاعات برند و متن پایانی",
            "icon": "☷",
            "preview": "navigation",
            "kind": "menu",
            "menu_location": "footer",
        },
    ]

    sections = HomepageSection.objects.filter(
        section_key__in=[
            item["key"] for item in section_definitions
            if item["kind"] == "section"
        ]
    ).prefetch_related("revisions")

    sections_by_key = {section.section_key: section for section in sections}

    homepage_cards = []

    for definition in section_definitions:
        card = dict(definition)
        card.update({
            "status": "تنظیم‌نشده",
            "status_class": "pending",
            "revision_label": "هنوز نسخه‌ای ثبت نشده",
            "detail": "",
            "href": "",
            "action_label": "ویرایشگر در مرحله بعد",
        })

        if definition["key"] == "hero":
            card.update({
                "href": reverse("feenet_content:hero_manage"),
                "action_label": "ویرایش Hero",
            })

        if definition["kind"] == "stats":
            card.update({
                "status": "ماژول مستقل فعال",
                "status_class": "active",
                "revision_label": "دارای مدیریت و تاریخچه مستقل",
                "href": reverse("feenet_content:stats_manage"),
                "action_label": "ورود به مدیریت آمار",
            })

        elif definition["key"] == "header":
            header_settings = SiteHeaderSettings.objects.filter(
                key=HEADER_SETTINGS_KEY
            ).first()

            card.update({
                "href": reverse("feenet_content:header_manage"),
                "action_label": "مدیریت سربرگ سایت",
            })

            if header_settings:
                if header_settings.published_revision_id:
                    if header_settings.draft_content != header_settings.published_content:
                        card["status"] = "پیش‌نویس جدید"
                        card["status_class"] = "draft"
                    else:
                        card["status"] = "منتشرشده"
                        card["status_class"] = "published"

                    card["revision_label"] = "نسخه منتشرشده: v{}".format(
                        header_settings.published_revision.revision_number
                    )
                else:
                    card["status"] = "پیش‌نویس"
                    card["status_class"] = "draft"
                    card["revision_label"] = "هنوز منتشر نشده"

                card["detail"] = "{} لینک در پیش‌نویس".format(
                    len(header_settings.draft_content.get("menu_items", []))
                    if isinstance(header_settings.draft_content, dict)
                    else 0
                )
            else:
                card["detail"] = "تنظیم لوگو، برند و منوی اصلی"

        elif definition["key"] == "footer":
            footer_settings = SiteFooterSettings.objects.filter(
                key=FOOTER_SETTINGS_KEY
            ).first()

            card.update({
                "href": reverse("feenet_content:footer_manage"),
                "action_label": "مدیریت پابرگ سایت",
            })

            if footer_settings:
                if footer_settings.published_revision_id:
                    if footer_settings.draft_content != footer_settings.published_content:
                        card["status"] = "پیش‌نویس جدید"
                        card["status_class"] = "draft"
                    else:
                        card["status"] = "منتشرشده"
                        card["status_class"] = "published"

                    card["revision_label"] = "نسخه منتشرشده: v{}".format(
                        footer_settings.published_revision.revision_number
                    )
                else:
                    card["status"] = "پیش‌نویس"
                    card["status_class"] = "draft"
                    card["revision_label"] = "هنوز منتشر نشده"

                columns = footer_settings.draft_content.get("columns", [])
                links = footer_settings.draft_content.get("links", [])
                card["detail"] = "{} ستون و {} لینک در پیش‌نویس".format(
                    len(columns) if isinstance(columns, list) else 0,
                    len(links) if isinstance(links, list) else 0,
                )
            else:
                card["status"] = "پیش‌نویس"
                card["status_class"] = "draft"
                card["revision_label"] = "هنوز منتشر نشده"
                card["detail"] = "مدیریت ستون‌ها، لینک‌ها و اطلاعات برند"

        elif definition["kind"] == "menu":
            menus = NavigationMenu.objects.filter(
                location=definition["menu_location"]
            ).prefetch_related("items")

            menu_count = menus.count()
            item_count = sum(menu.items.count() for menu in menus)
            enabled_count = menus.filter(is_enabled=True).count()

            if menu_count:
                card["status"] = (
                    "منوی فعال" if enabled_count else "منوی غیرفعال"
                )
                card["status_class"] = (
                    "published" if enabled_count else "draft"
                )
                card["revision_label"] = "{} منو ثبت شده".format(menu_count)
                card["detail"] = "{} لینک ثبت‌شده".format(item_count)
            else:
                card["detail"] = "هنوز منویی در این موقعیت ثبت نشده است"

            card["action_label"] = "مدیریت منو در مرحله بعد"

        else:
            section = sections_by_key.get(definition["key"])

            if section:
                revisions = list(section.revisions.all())
                latest_revision = revisions[0] if revisions else None
                published_revisions = [
                    revision for revision in revisions
                    if revision.is_published
                ]
                published_revision = (
                    published_revisions[0] if published_revisions else None
                )

                if latest_revision and not latest_revision.is_published:
                    if published_revision:
                        card["status"] = "پیش‌نویس جدید"
                        card["status_class"] = "draft"
                    else:
                        card["status"] = "پیش‌نویس"
                        card["status_class"] = "draft"
                elif published_revision:
                    card["status"] = (
                        "منتشرشده" if section.is_enabled
                        else "انتشار غیرفعال"
                    )
                    card["status_class"] = (
                        "published" if section.is_enabled else "draft"
                    )
                else:
                    card["status"] = "منتشرنشده"
                    card["status_class"] = "pending"

                if latest_revision:
                    card["revision_label"] = "آخرین نسخه: v{}".format(
                        latest_revision.revision_number
                    )
                card["detail"] = "{} نسخه ثبت‌شده".format(len(revisions))
                if definition["key"] != "hero":
                    card["action_label"] = "ویرایشگر اختصاصی در مرحله بعد"

        homepage_cards.append(card)

    context = {
        "active_workspace_label": "مدیریت محتوای FEENET",
        "workspace_account_url": "/users/account/?next=/studio/",
        "active_section": "dashboard",
        "homepage_cards": homepage_cards,
    }

    return render(
        request,
        "feenet_content/dashboard.html",
        context,
    )


@studio_required
def page_list(request):
    pages = ContentPage.objects.all()

    search_query = request.GET.get("q", "").strip()
    selected_status = request.GET.get("status", "").strip()

    if search_query:
        pages = pages.filter(
            Q(title__icontains=search_query)
            | Q(slug__icontains=search_query)
            | Q(summary__icontains=search_query)
        )

    valid_statuses = [
        value for value, label
        in ContentPage.STATUS_CHOICES
    ]

    if selected_status in valid_statuses:
        pages = pages.filter(status=selected_status)
    else:
        selected_status = ""

    return render(
        request,
        "feenet_content/pages_list.html",
        studio_page_context({
            "pages": pages.order_by("-updated_at"),
            "search_query": search_query,
            "selected_status": selected_status,
            "status_choices": ContentPage.STATUS_CHOICES,
            "total_pages": ContentPage.objects.count(),
            "draft_count": ContentPage.objects.filter(status="draft").count(),
            "published_count": ContentPage.objects.filter(status="published").count(),
            "archived_count": ContentPage.objects.filter(status="archived").count(),
        }),
    )


@studio_required
def page_create(request):
    if request.method == "POST":
        form = ContentPageForm(request.POST)

        if form.is_valid():
            with transaction.atomic():
                page = form.save(commit=False)
                page.created_by = request.user
                page.updated_by = request.user
                page.status = "draft"
                page.save()
                create_page_revision(page, request.user)

            messages.success(request, "صفحه جدید با موفقیت ذخیره شد.")
            return redirect("feenet_content:page_list")
    else:
        form = ContentPageForm()

    return render(
        request,
        "feenet_content/page_form.html",
        studio_page_context({
            "form": form,
            "page": None,
            "form_title": "ساخت صفحه جدید",
        }),
    )


@studio_required
def page_edit(request, page_id):
    page = get_object_or_404(ContentPage, pk=page_id)

    if request.method == "POST":
        form = ContentPageForm(request.POST, instance=page)

        if form.is_valid():
            with transaction.atomic():
                locked_page = ContentPage.objects.select_for_update().get(
                    pk=page.pk
                )

                old_values = (
                    locked_page.title,
                    locked_page.slug,
                    locked_page.summary,
                    locked_page.body,
                    locked_page.html_content,
                    locked_page.css_content,
                    locked_page.js_content,
                    locked_page.seo_title,
                    locked_page.seo_description,
                )

                for field in (
                    "title",
                    "slug",
                    "summary",
                    "body",
                    "html_content",
                    "css_content",
                    "js_content",
                    "seo_title",
                    "seo_description",
                ):
                    setattr(
                        locked_page,
                        field,
                        form.cleaned_data[field],
                    )

                locked_page.updated_by = request.user

                new_values = (
                    locked_page.title,
                    locked_page.slug,
                    locked_page.summary,
                    locked_page.body,
                    locked_page.html_content,
                    locked_page.css_content,
                    locked_page.js_content,
                    locked_page.seo_title,
                    locked_page.seo_description,
                )

                locked_page.save()

                if old_values != new_values:
                    create_page_revision(locked_page, request.user)

            messages.success(request, "تغییرات صفحه با موفقیت ذخیره شد.")
            return redirect("feenet_content:page_list")
    else:
        form = ContentPageForm(instance=page)

    return render(
        request,
        "feenet_content/page_form.html",
        studio_page_context({
            "form": form,
            "page": page,
            "form_title": "ویرایش صفحه",
        }),
    )


@studio_required
@require_POST
def page_publish(request, page_id):
    with transaction.atomic():
        page = get_object_or_404(
            ContentPage.objects.select_for_update(),
            pk=page_id,
        )

        if page.status != "published":
            page.status = "published"

            if page.published_at is None:
                page.published_at = timezone.now()

            page.updated_by = request.user
            page.save()
            create_page_revision(page, request.user)

    return redirect("feenet_content:page_list")


@studio_required
@require_POST
def page_archive(request, page_id):
    with transaction.atomic():
        page = get_object_or_404(
            ContentPage.objects.select_for_update(),
            pk=page_id,
        )

        if page.status != "archived":
            page.status = "archived"
            page.updated_by = request.user
            page.save()
            create_page_revision(page, request.user)

    return redirect("feenet_content:page_list")


@studio_required
def page_revisions(request, page_id):
    page = get_object_or_404(ContentPage, pk=page_id)

    revisions = page.revisions.select_related(
        "created_by"
    ).order_by("-revision_number")

    return render(
        request,
        "feenet_content/page_revisions.html",
        studio_page_context({"page": page, "revisions": revisions}),
    )


@studio_required
@require_POST
def page_restore_revision(request, page_id, revision_id):
    with transaction.atomic():
        page = get_object_or_404(
            ContentPage.objects.select_for_update(),
            pk=page_id,
        )

        revision = get_object_or_404(
            PageRevision,
            pk=revision_id,
            page=page,
        )

        page.title = revision.title
        page.slug = revision.slug
        page.summary = revision.summary
        page.body = revision.body
        page.html_content = revision.html_content
        page.css_content = revision.css_content
        page.js_content = revision.js_content
        page.status = revision.status
        page.seo_title = revision.seo_title
        page.seo_description = revision.seo_description

        if page.status == "published" and page.published_at is None:
            page.published_at = timezone.now()

        page.updated_by = request.user
        page.save()

        create_page_revision(page, request.user)

    return redirect("feenet_content:page_revisions", page_id=page.pk)


def public_page(request, slug):
    page = get_object_or_404(
        ContentPage,
        slug=slug,
        status="published",
    )
    return render(request, "feenet_content/public_page.html", {"page": page})


def public_media_asset(request, file_path):
    allowed_prefix = "feenet_content/media/"
    allowed_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".pdf": "application/pdf",
    }

    relative_path = Path(file_path)

    if (
        not file_path.startswith(allowed_prefix)
        or "\\" in file_path
        or ".." in relative_path.parts
    ):
        raise Http404

    content_type = allowed_types.get(relative_path.suffix.lower())
    if not content_type:
        raise Http404

    asset = get_object_or_404(MediaAsset, file=file_path)

    try:
        file_handle = asset.file.open("rb")
    except (OSError, ValueError):
        raise Http404

    response = FileResponse(file_handle, content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    return response


@studio_required
def media_list(request):
    assets = MediaAsset.objects.select_related("uploaded_by").all()
    search_query = request.GET.get("q", "").strip()

    if search_query:
        assets = assets.filter(
            Q(title__icontains=search_query)
            | Q(file__icontains=search_query)
            | Q(alt_text__icontains=search_query)
            | Q(description__icontains=search_query)
        )

    paginator = Paginator(assets, 24)
    page_obj = paginator.get_page(request.GET.get("page"))
    media_items = list(page_obj.object_list)

    for asset in media_items:
        asset.is_image = Path(asset.file.name).suffix.lower() in {
            ".jpg", ".jpeg", ".png", ".webp", ".gif"
        }

    return render(
        request,
        "feenet_content/media_list.html",
        studio_page_context({
            "active_section": "media",
            "media_assets": media_items,
            "page_obj": page_obj,
            "search_query": search_query,
            "total_media": MediaAsset.objects.count(),
        }),
    )


@studio_required
def media_upload(request):
    if request.method == "POST":
        form = MediaAssetUploadForm(request.POST, request.FILES)

        if form.is_valid():
            asset = form.save(commit=False)
            asset.uploaded_by = request.user

            if not asset.title:
                asset.title = Path(asset.file.name).stem[:255]

            asset.save()
            messages.success(request, "فایل با موفقیت به کتابخانه رسانه اضافه شد.")
            return redirect("feenet_content:media_list")
    else:
        form = MediaAssetUploadForm()

    return render(
        request,
        "feenet_content/media_form.html",
        studio_page_context({
            "active_section": "media",
            "form": form,
            "form_title": "افزودن رسانه",
            "media_asset": None,
        }),
    )


@studio_required
def media_edit(request, media_id):
    asset = get_object_or_404(MediaAsset, pk=media_id)

    if request.method == "POST":
        form = MediaAssetMetadataForm(request.POST, instance=asset)

        if form.is_valid():
            form.save()
            messages.success(request, "مشخصات رسانه ذخیره شد.")
            return redirect("feenet_content:media_list")
    else:
        form = MediaAssetMetadataForm(instance=asset)

    return render(
        request,
        "feenet_content/media_form.html",
        studio_page_context({
            "active_section": "media",
            "form": form,
            "form_title": "ویرایش مشخصات رسانه",
            "media_asset": asset,
        }),
    )

# Homepage statistics management
HOMEPAGE_STATS_SECTION_KEY = "homepage_stats"
HOMEPAGE_STATS_DEFAULTS = {
    "project_count": 1248,
    "designer_count": 2,
}


def _clean_homepage_stats(raw_content):
    if not isinstance(raw_content, dict):
        return dict(HOMEPAGE_STATS_DEFAULTS)

    form = HomepageStatsForm(data=raw_content)
    if form.is_valid():
        return form.cleaned_data

    return dict(HOMEPAGE_STATS_DEFAULTS)


def _create_homepage_stats_revision(section, user, content, is_published=False):
    latest_number = section.revisions.aggregate(
        max_number=Max("revision_number")
    )["max_number"] or 0

    return ContentRevision.objects.create(
        section=section,
        revision_number=latest_number + 1,
        title=section.title,
        section_type=section.section_type,
        content=dict(content),
        sort_order=section.sort_order,
        is_enabled=section.is_enabled,
        is_published=is_published,
        created_by=user,
    )


def _get_homepage_stats_section():
    return HomepageSection.objects.filter(
        section_key=HOMEPAGE_STATS_SECTION_KEY
    ).first()


@studio_required
def stats_manage(request):
    section = _get_homepage_stats_section()

    if request.method == "POST":
        form = HomepageStatsForm(request.POST)
        if form.is_valid():
            content = form.cleaned_data

            with transaction.atomic():
                section, created = HomepageSection.objects.get_or_create(
                    section_key=HOMEPAGE_STATS_SECTION_KEY,
                    defaults={
                        "title": "آمار صفحه اصلی",
                        "section_type": "custom",
                        "content": dict(HOMEPAGE_STATS_DEFAULTS),
                        "is_enabled": True,
                        "created_by": request.user,
                        "updated_by": request.user,
                    },
                )

                section = HomepageSection.objects.select_for_update().get(
                    pk=section.pk
                )

                current_form = HomepageStatsForm(data=section.content)
                current_is_valid = current_form.is_valid()
                current_content = (
                    current_form.cleaned_data if current_is_valid else None
                )

                if created or not current_is_valid or current_content != content:
                    section.content = dict(content)
                    section.is_enabled = True
                    section.updated_by = request.user
                    section.save()

                    _create_homepage_stats_revision(
                        section,
                        request.user,
                        content,
                        is_published=False,
                    )

            messages.success(request, "پیش‌نویس آمار صفحه اصلی ذخیره شد.")
            return redirect("feenet_content:stats_manage")
    else:
        initial = (
            _clean_homepage_stats(section.content)
            if section else dict(HOMEPAGE_STATS_DEFAULTS)
        )
        form = HomepageStatsForm(initial=initial)

    latest_published = None
    if section:
        latest_published = section.revisions.filter(
            is_published=True
        ).order_by("-revision_number").first()

    context = studio_page_context({
        "active_section": "stats",
        "form": form,
        "section": section,
        "latest_published": latest_published,
    })
    return render(request, "feenet_content/stats_manage.html", context)


@studio_required
@require_POST
def stats_publish(request):
    with transaction.atomic():
        section = HomepageSection.objects.select_for_update().filter(
            section_key=HOMEPAGE_STATS_SECTION_KEY
        ).first()

        if not section:
            messages.warning(
                request,
                "ابتدا پیش‌نویس آمار را ذخیره کنید."
            )
            return redirect("feenet_content:stats_manage")

        form = HomepageStatsForm(data=section.content)
        if not form.is_valid():
            messages.error(
                request,
                "محتوای پیش‌نویس معتبر نیست؛ ابتدا آن را اصلاح و ذخیره کنید."
            )
            return redirect("feenet_content:stats_manage")

        content = form.cleaned_data
        section.content = dict(content)
        section.is_enabled = True
        section.is_published = True
        section.published_at = timezone.now()
        section.updated_by = request.user
        section.save()

        _create_homepage_stats_revision(
            section,
            request.user,
            content,
            is_published=True,
        )

    messages.success(request, "نسخه جدید آمار صفحه اصلی منتشر شد.")
    return redirect("feenet_content:stats_manage")

@studio_required
def stats_revisions(request):
    section = _get_homepage_stats_section()
    revisions = (
        section.revisions.select_related("created_by").order_by(
            "-revision_number"
        )
        if section else ContentRevision.objects.none()
    )

    context = studio_page_context({
        "active_section": "stats",
        "section": section,
        "revisions": revisions,
    })
    return render(request, "feenet_content/stats_revisions.html", context)


@studio_required
@require_POST
def stats_restore_revision(request, revision_id):
    with transaction.atomic():
        section = HomepageSection.objects.select_for_update().filter(
            section_key=HOMEPAGE_STATS_SECTION_KEY
        ).first()

        if not section:
            raise Http404("Homepage statistics section not found.")

        revision = get_object_or_404(
            ContentRevision,
            pk=revision_id,
            section=section,
        )

        form = HomepageStatsForm(data=revision.content)
        if not form.is_valid():
            messages.error(
                request,
                "محتوای این نسخه معتبر نیست و قابل بازیابی نیست."
            )
            return redirect("feenet_content:stats_revisions")

        content = form.cleaned_data
        section.content = dict(content)
        section.updated_by = request.user
        section.save()

        _create_homepage_stats_revision(
            section,
            request.user,
            content,
            is_published=False,
        )

    messages.success(
        request,
        "نسخه انتخاب‌شده به‌عنوان پیش‌نویس جدید بازیابی شد. برای نمایش عمومی، آن را منتشر کنید."
    )
    return redirect("feenet_content:stats_manage")


# ---------------------------------------------------------------------
# Homepage sections CMS
# ---------------------------------------------------------------------

from .forms import (
    HomepageSectionForm,
    HomepageSectionItemFormSet,
)


def _create_homepage_section_revision(section, user, is_published=False):
    revision_number = (
        section.revisions.aggregate(value=Max("revision_number"))["value"] or 0
    ) + 1

    return ContentRevision.objects.create(
        section=section,
        revision_number=revision_number,
        title=section.title,
        section_type=section.section_type,
        content=section.content,
        sort_order=section.sort_order,
        is_enabled=section.is_enabled,
        is_published=is_published,
        created_by=user,
    )



HERO_SECTION_KEY = "hero"


def _hero_default_content():
    return {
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


def _hero_content_dict(content):
    result = _hero_default_content()
    if isinstance(content, dict):
        result.update(content)
    return result


def _hero_form_initial(content):
    content = _hero_content_dict(content)
    return {
        "kicker": content.get("kicker", ""),
        "heading_first": content.get("heading_first", ""),
        "heading_second": content.get("heading_second", ""),
        "description": content.get("description", ""),
        "primary_label": content.get("primary_label", ""),
        "primary_url": content.get("primary_url", ""),
        "secondary_label": content.get("secondary_label", ""),
        "secondary_url": content.get("secondary_url", ""),
        "image_asset": content.get("image_asset_id") or "",
        "image_alt": content.get("image_alt", ""),
    }


def _hero_form_data(content):
    return _hero_form_initial(content)


def _hero_content_from_form(form):
    cleaned = form.cleaned_data
    image_asset = cleaned.get("image_asset")
    return {
        "kicker": cleaned["kicker"],
        "heading_first": cleaned["heading_first"],
        "heading_second": cleaned["heading_second"],
        "description": cleaned["description"],
        "primary_label": cleaned["primary_label"],
        "primary_url": cleaned["primary_url"],
        "secondary_label": cleaned["secondary_label"],
        "secondary_url": cleaned["secondary_url"],
        "image_asset_id": image_asset.pk if image_asset else None,
        "image_alt": cleaned["image_alt"],
    }


def _hero_section_queryset():
    return HomepageSection.objects.filter(section_key=HERO_SECTION_KEY)


@studio_required
def hero_manage(request):
    section = _hero_section_queryset().first()
    current_content = _hero_content_dict(section.content if section else {})

    if request.method == "POST":
        form = HomepageHeroForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                section = _hero_section_queryset().select_for_update().first()

                if section is None:
                    section = HomepageSection.objects.create(
                        section_key=HERO_SECTION_KEY,
                        title="بخش آغازین Hero",
                        section_type="hero",
                        content=_hero_content_from_form(form),
                        sort_order=0,
                        is_enabled=True,
                        is_published=False,
                        created_by=request.user,
                        updated_by=request.user,
                    )
                else:
                    section.title = "بخش آغازین Hero"
                    section.section_type = "hero"
                    section.content = _hero_content_from_form(form)
                    section.updated_by = request.user
                    section.save(update_fields=[
                        "title", "section_type", "content",
                        "updated_by", "updated_at"
                    ])

                _create_homepage_section_revision(
                    section, request.user, is_published=False
                )

            messages.success(request, "پیش‌نویس Hero ذخیره شد.")
            return redirect("feenet_content:hero_manage")
    else:
        form = HomepageHeroForm(initial=_hero_form_initial(current_content))

    published_revision = None
    latest_revision = None
    image_asset = None

    if section:
        published_revision = section.revisions.filter(is_published=True).first()
        latest_revision = section.revisions.first()
        image_asset_id = current_content.get("image_asset_id")
        if image_asset_id:
            image_asset = MediaAsset.objects.filter(pk=image_asset_id).first()

    return render(
        request,
        "feenet_content/hero_manage.html",
        studio_page_context({
            "active_section": "hero",
            "form": form,
            "hero_section": section,
            "published_revision": published_revision,
            "latest_revision": latest_revision,
            "hero_image_asset": image_asset,
            "hero_revisions_url": reverse("feenet_content:hero_revisions"),
            "media_library_url": reverse("feenet_content:media_list"),
        })
    )


@studio_required
@require_POST
def hero_publish(request):
    section = get_object_or_404(_hero_section_queryset())
    form = HomepageHeroForm(data=_hero_form_data(section.content))

    if not form.is_valid():
        messages.error(
            request,
            "پیش‌نویس معتبر نیست؛ ابتدا آن را در ویرایشگر اصلاح و ذخیره کنید."
        )
        return redirect("feenet_content:hero_manage")

    with transaction.atomic():
        section = get_object_or_404(
            _hero_section_queryset().select_for_update(),
            pk=section.pk
        )
        form = HomepageHeroForm(data=_hero_form_data(section.content))

        if not form.is_valid():
            messages.error(request, "محتوای Hero قابل انتشار نیست.")
            return redirect("feenet_content:hero_manage")

        section.content = _hero_content_from_form(form)
        section.title = "بخش آغازین Hero"
        section.section_type = "hero"
        section.is_enabled = True
        section.is_published = True
        section.published_at = timezone.now()
        section.updated_by = request.user
        section.save(update_fields=[
            "content", "title", "section_type", "is_enabled",
            "is_published", "published_at", "updated_by", "updated_at"
        ])

        _create_homepage_section_revision(
            section, request.user, is_published=True
        )

    messages.success(request, "نسخه Hero منتشر شد.")
    return redirect("feenet_content:hero_manage")


@studio_required
def hero_revisions(request):
    section = _hero_section_queryset().first()
    revisions = (
        section.revisions.select_related("created_by").all()
        if section else []
    )

    return render(
        request,
        "feenet_content/hero_revisions.html",
        studio_page_context({
            "active_section": "hero",
            "hero_section": section,
            "revisions": revisions,
            "hero_manage_url": reverse("feenet_content:hero_manage"),
        })
    )


@studio_required
@require_POST
def hero_restore_revision(request, revision_id):
    section = get_object_or_404(_hero_section_queryset())
    revision = get_object_or_404(
        ContentRevision,
        pk=revision_id,
        section=section
    )
    form = HomepageHeroForm(data=_hero_form_data(revision.content))

    if not form.is_valid():
        messages.error(
            request,
            "این نسخه قابل بازگردانی نیست؛ احتمالاً تصویر آن از کتابخانه حذف شده است."
        )
        return redirect("feenet_content:hero_revisions")

    with transaction.atomic():
        section = get_object_or_404(
            _hero_section_queryset().select_for_update(),
            pk=section.pk
        )
        section.content = _hero_content_from_form(form)
        section.title = "بخش آغازین Hero"
        section.section_type = "hero"
        section.updated_by = request.user
        section.save(update_fields=[
            "content", "title", "section_type",
            "updated_by", "updated_at"
        ])

        _create_homepage_section_revision(
            section, request.user, is_published=False
        )

    messages.success(
        request,
        "نسخه انتخاب‌شده به‌عنوان پیش‌نویس جدید بازگردانی شد؛ نسخه منتشرشده تغییر نکرد."
    )
    return redirect("feenet_content:hero_manage")



# ============================================================
# Dedicated site header editor
# ============================================================

HEADER_SETTINGS_KEY = "main_header"


def _header_default_content():
    return {
        "brand_title": "FEE",
        "logo_asset_id": None,
        "beta_enabled": True,
        "beta_label": "نسخه بتا",
        "login_label": "ورود",
        "login_url": "/accounts/login/",
        "mobile_menu_enabled": True,
        "mobile_menu_label": "باز کردن منو",
        "menu_items": [
            {"client_key": "nav-1", "parent_key": "", "title": "خانه",
             "url": "/", "page_id": None, "page_title": "",
             "sort_order": 0, "is_active": True, "open_in_new_tab": False},
            {"client_key": "nav-2", "parent_key": "", "title": "اینجا کجاست؟",
             "url": "#about", "page_id": None, "page_title": "",
             "sort_order": 1, "is_active": True, "open_in_new_tab": False},
            {"client_key": "nav-3", "parent_key": "", "title": "مشاور",
             "url": "#consultants", "page_id": None, "page_title": "",
             "sort_order": 2, "is_active": True, "open_in_new_tab": False},
            {"client_key": "nav-4", "parent_key": "", "title": "کارگاه‌ها",
             "url": "#workshops", "page_id": None, "page_title": "",
             "sort_order": 3, "is_active": True, "open_in_new_tab": False},
            {"client_key": "nav-5", "parent_key": "", "title": "طراحان",
             "url": "#designers", "page_id": None, "page_title": "",
             "sort_order": 4, "is_active": True, "open_in_new_tab": False},
            {"client_key": "nav-6", "parent_key": "", "title": "ابزارها",
             "url": "#tools", "page_id": None, "page_title": "",
             "sort_order": 5, "is_active": True, "open_in_new_tab": False},
            {"client_key": "nav-7", "parent_key": "", "title": "تماس با ما",
             "url": "#contact", "page_id": None, "page_title": "",
             "sort_order": 6, "is_active": True, "open_in_new_tab": False},
        ],
    }


def _header_content_dict(content):
    result = _header_default_content()
    if isinstance(content, dict):
        result.update(content)
    if not isinstance(result.get("menu_items"), list):
        result["menu_items"] = []
    return result


def _get_header_settings():
    defaults = {"draft_content": _header_default_content()}
    settings_obj, created = SiteHeaderSettings.objects.get_or_create(
        key=HEADER_SETTINGS_KEY,
        defaults=defaults,
    )

    if (
        not created
        and not settings_obj.draft_content
        and not settings_obj.published_content
    ):
        settings_obj.draft_content = _header_default_content()
        settings_obj.save(update_fields=["draft_content", "updated_at"])

    return settings_obj


def _header_form_initial(content):
    content = _header_content_dict(content)
    return {
        "brand_title": content.get("brand_title", "FEE"),
        "logo_asset": content.get("logo_asset_id") or "",
        "beta_enabled": content.get("beta_enabled", False),
        "beta_label": content.get("beta_label", ""),
        "login_label": content.get("login_label", "ورود"),
        "login_url": content.get("login_url", "/accounts/login/"),
        "mobile_menu_enabled": content.get("mobile_menu_enabled", True),
        "mobile_menu_label": content.get(
            "mobile_menu_label", "باز کردن منو"
        ),
    }


def _header_menu_formset_initial(content):
    content = _header_content_dict(content)
    result = []

    for item in content.get("menu_items", []):
        if not isinstance(item, dict):
            continue

        result.append({
            "client_key": item.get("client_key", ""),
            "parent_key": item.get("parent_key", ""),
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "page": "",
            "sort_order": item.get("sort_order", 0),
            "is_active": item.get("is_active", True),
            "open_in_new_tab": item.get("open_in_new_tab", False),
        })

    return result


def _header_menu_structure_error(items):
    if not isinstance(items, list):
        return "ساختار منوی پیش‌نویس معتبر نیست."

    if len(items) > 30:
        return "تعداد لینک‌های منو نمی‌تواند بیشتر از ۳۰ مورد باشد."

    keys = set()
    parents = {}

    for item in items:
        if not isinstance(item, dict):
            return "ساختار یکی از لینک‌های منو معتبر نیست."

        key = str(item.get("client_key") or "").strip()
        parent = str(item.get("parent_key") or "").strip()
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()

        if not key or key in keys:
            return "شناسه لینک‌های منو باید خالی نباشد و تکراری نباشد."

        if not title or len(title) > 150:
            return "عنوان یکی از لینک‌های منو معتبر نیست."

        if not url:
            return "نشانی یکی از لینک‌های منو خالی است."

        try:
            SiteHeaderForm.validate_local_or_http_url(url)
        except Exception:
            return "نشانی یکی از لینک‌های منو معتبر نیست."

        keys.add(key)
        parents[key] = parent

    for key, parent in parents.items():
        if parent and parent not in keys:
            return "یکی از زیرمنوها به لینک والد معتبری متصل نیست."
        if parent == key:
            return "یک لینک نمی‌تواند والد خودش باشد."

    for key in parents:
        visited = set()
        current = key
        while parents.get(current):
            current = parents[current]
            if current in visited or current == key:
                return "ساختار والد و زیرمنوی لینک‌ها دارای چرخه است."
            visited.add(current)

    return ""


def _header_content_from_forms(form, formset):
    cleaned = form.cleaned_data
    logo_asset = cleaned.get("logo_asset")
    menu_items = []

    for index, item in enumerate(formset.cleaned_data):
        if not item or item.get("DELETE"):
            continue

        title = (item.get("title") or "").strip()
        url = (item.get("url") or "").strip()
        page = item.get("page")

        if not title:
            continue

        page_id = None
        page_title = ""

        if page:
            page_id = page.pk
            page_title = page.title
            url = "/{}/".format(page.slug.strip("/"))

        client_key = (item.get("client_key") or "").strip()
        if not client_key:
            client_key = "item-{}".format(index + 1)

        menu_items.append({
            "client_key": client_key,
            "parent_key": (item.get("parent_key") or "").strip(),
            "title": title,
            "url": url,
            "page_id": page_id,
            "page_title": page_title,
            "sort_order": (
                item.get("sort_order")
                if item.get("sort_order") is not None
                else index
            ),
            "is_active": bool(item.get("is_active")),
            "open_in_new_tab": bool(item.get("open_in_new_tab")),
        })

    menu_items.sort(key=lambda item: item["sort_order"])

    error = _header_menu_structure_error(menu_items)
    if error:
        return None, error

    return {
        "brand_title": cleaned["brand_title"].strip(),
        "logo_asset_id": logo_asset.pk if logo_asset else None,
        "beta_enabled": bool(cleaned.get("beta_enabled")),
        "beta_label": cleaned.get("beta_label", "").strip(),
        "login_label": cleaned["login_label"].strip(),
        "login_url": cleaned["login_url"].strip(),
        "mobile_menu_enabled": bool(cleaned.get("mobile_menu_enabled")),
        "mobile_menu_label": cleaned.get("mobile_menu_label", "").strip(),
        "menu_items": menu_items,
    }, ""


def _header_snapshot_error(content):
    if not isinstance(content, dict):
        return "ساختار تنظیمات هدر معتبر نیست."

    form = SiteHeaderForm(data=_header_form_initial(content))
    if not form.is_valid():
        return "تنظیمات برند یا دکمه ورود معتبر نیست؛ پیش‌نویس را بررسی کنید."

    items = content.get("menu_items", [])
    error = _header_menu_structure_error(items)
    if error:
        return error

    return ""


@studio_required
def header_manage(request):
    settings_obj = _get_header_settings()
    current_content = _header_content_dict(settings_obj.draft_content)

    if request.method == "POST":
        form = SiteHeaderForm(request.POST)
        formset = HeaderMenuItemFormSet(request.POST, prefix="menu")

        form_valid = form.is_valid()
        formset_valid = formset.is_valid()

        if form_valid and formset_valid:
            content, error = _header_content_from_forms(form, formset)

            if error:
                messages.error(request, error)
            else:
                with transaction.atomic():
                    locked_settings = SiteHeaderSettings.objects.select_for_update().get(
                        pk=settings_obj.pk
                    )
                    locked_settings.draft_content = content
                    locked_settings.updated_by = request.user
                    locked_settings.save(update_fields=[
                        "draft_content", "updated_by", "updated_at"
                    ])

                messages.success(request, "پیش‌نویس سربرگ ذخیره شد.")
                return redirect("feenet_content:header_manage")
    else:
        form = SiteHeaderForm(
            initial=_header_form_initial(current_content)
        )
        formset = HeaderMenuItemFormSet(
            initial=_header_menu_formset_initial(current_content),
            prefix="menu",
        )

    settings_obj.refresh_from_db()
    latest_revision = settings_obj.revisions.select_related(
        "created_by"
    ).first()

    return render(
        request,
        "feenet_content/header_manage.html",
        studio_page_context({
            "active_section": "header",
            "form": form,
            "formset": formset,
            "header_settings": settings_obj,
            "latest_revision": latest_revision,
            "published_revision": settings_obj.published_revision,
            "has_published_header": bool(settings_obj.published_revision_id),
        })
    )


@studio_required
@require_POST
def header_publish(request):
    settings_obj = _get_header_settings()

    with transaction.atomic():
        locked_settings = SiteHeaderSettings.objects.select_for_update().get(
            pk=settings_obj.pk
        )
        snapshot = copy.deepcopy(
            _header_content_dict(locked_settings.draft_content)
        )

        error = _header_snapshot_error(snapshot)
        if error:
            messages.error(request, error)
            return redirect("feenet_content:header_manage")

        revision_number = (
            locked_settings.revisions.aggregate(
                value=Max("revision_number")
            )["value"] or 0
        ) + 1

        published_at = timezone.now()
        revision = HeaderRevision.objects.create(
            settings=locked_settings,
            revision_number=revision_number,
            snapshot=snapshot,
            created_by=request.user,
            published_at=published_at,
        )

        locked_settings.published_content = snapshot
        locked_settings.published_revision = revision
        locked_settings.published_at = published_at
        locked_settings.updated_by = request.user
        locked_settings.save(update_fields=[
            "published_content",
            "published_revision",
            "published_at",
            "updated_by",
            "updated_at",
        ])

    messages.success(
        request,
        "نسخه سربرگ با موفقیت منتشر شد."
    )
    return redirect("feenet_content:header_manage")


@studio_required
def header_revisions(request):
    settings_obj = _get_header_settings()
    revisions = settings_obj.revisions.select_related(
        "created_by"
    ).all()

    return render(
        request,
        "feenet_content/header_revisions.html",
        studio_page_context({
            "active_section": "header",
            "header_settings": settings_obj,
            "revisions": revisions,
            "header_manage_url": reverse("feenet_content:header_manage"),
        })
    )


@studio_required
@require_POST
def header_restore_revision(request, revision_id):
    settings_obj = _get_header_settings()
    revision = get_object_or_404(
        HeaderRevision,
        pk=revision_id,
        settings=settings_obj,
    )

    snapshot = copy.deepcopy(revision.snapshot)
    error = _header_snapshot_error(snapshot)

    if error:
        messages.error(
            request,
            "این نسخه قابل بازگردانی نیست: {}".format(error)
        )
        return redirect("feenet_content:header_revisions")

    with transaction.atomic():
        locked_settings = SiteHeaderSettings.objects.select_for_update().get(
            pk=settings_obj.pk
        )
        locked_settings.draft_content = snapshot
        locked_settings.updated_by = request.user
        locked_settings.save(update_fields=[
            "draft_content", "updated_by", "updated_at"
        ])

    messages.success(
        request,
        "نسخه انتخاب‌شده به پیش‌نویس بازگردانی شد؛ برای اعمال عمومی باید آن را منتشر کنید."
    )
    return redirect("feenet_content:header_manage")


def _homepage_section_form_initial(section):
    content = section.content if isinstance(section.content, dict) else {}
    initial = {
        "section_key": section.section_key,
        "title": section.title,
        "section_type": section.section_type,
        "sort_order": section.sort_order,
        "is_enabled": section.is_enabled,
    }
    for field in (
        "eyebrow",
        "heading",
        "lead",
        "body",
        "image",
        "image_alt",
        "primary_label",
        "primary_url",
        "secondary_label",
        "secondary_url",
    ):
        initial[field] = content.get(field, "")
    return initial


def _homepage_section_items(section):
    content = section.content if isinstance(section.content, dict) else {}
    items = content.get("items", [])
    return items if isinstance(items, list) else []


@login_required
@studio_required
def sections_list(request):
    sections = HomepageSection.objects.exclude(
        section_key="homepage_stats"
    ).order_by("sort_order", "id")

    context = studio_page_context()
    context.update({
        "active_section": "sections",
        "sections": sections,
    })
    return render(
        request,
        "feenet_content/sections_list.html",
        context,
    )


@login_required
@studio_required
def section_create(request):
    if request.method == "POST":
        form = HomepageSectionForm(request.POST)
        item_formset = HomepageSectionItemFormSet(
            request.POST,
            prefix="items",
        )

        if form.is_valid() and item_formset.is_valid():
            data = form.cleaned_data
            section_key = data["section_key"]

            with transaction.atomic():
                if HomepageSection.objects.select_for_update().filter(
                    section_key=section_key
                ).exists():
                    form.add_error(
                        "section_key",
                        "این شناسه قبلاً برای یک سکشن ثبت شده است.",
                    )
                else:
                    content = {
                        key: data.get(key, "")
                        for key in (
                            "eyebrow",
                            "heading",
                            "lead",
                            "body",
                            "image",
                            "image_alt",
                            "primary_label",
                            "primary_url",
                            "secondary_label",
                            "secondary_url",
                        )
                    }
                    content["items"] = [
                        {
                            key: item.get(key, "")
                            for key in (
                                "eyebrow",
                                "title",
                                "subtitle",
                                "description",
                                "meta",
                                "image",
                                "image_alt",
                                "icon",
                                "link_label",
                                "link_url",
                            )
                        }
                        for item in item_formset.cleaned_data
                        if item and not item.get("DELETE", False)
                        and any(
                            item.get(key)
                            for key in (
                                "eyebrow",
                                "title",
                                "subtitle",
                                "description",
                                "meta",
                                "image",
                                "icon",
                                "link_label",
                                "link_url",
                            )
                        )
                    ]

                    section = HomepageSection.objects.create(
                        section_key=section_key,
                        title=data["title"],
                        section_type=data["section_type"],
                        content=content,
                        sort_order=data["sort_order"],
                        is_enabled=data["is_enabled"],
                        is_published=False,
                        created_by=request.user,
                        updated_by=request.user,
                    )
                    _create_homepage_section_revision(
                        section,
                        request.user,
                        is_published=False,
                    )
                    messages.success(
                        request,
                        "سکشن جدید به‌صورت پیش‌نویس ذخیره شد.",
                    )
                    return redirect("feenet_content:sections_list")
    else:
        form = HomepageSectionForm()
        item_formset = HomepageSectionItemFormSet(prefix="items")

    context = studio_page_context()
    context.update({
        "active_section": "sections",
        "form": form,
        "item_formset": item_formset,
        "page_title": "ساخت سکشن صفحه اصلی",
        "is_new": True,
    })
    return render(
        request,
        "feenet_content/section_form.html",
        context,
    )


@login_required
@studio_required
def section_edit(request, section_id):
    section = get_object_or_404(
        HomepageSection.objects.exclude(section_key="homepage_stats"),
        pk=section_id,
    )

    if request.method == "POST":
        form = HomepageSectionForm(request.POST)
        form.fields["section_key"].disabled = True
        item_formset = HomepageSectionItemFormSet(
            request.POST,
            prefix="items",
        )

        if form.is_valid() and item_formset.is_valid():
            data = form.cleaned_data
            content = {
                key: data.get(key, "")
                for key in (
                    "eyebrow",
                    "heading",
                    "lead",
                    "body",
                    "image",
                    "image_alt",
                    "primary_label",
                    "primary_url",
                    "secondary_label",
                    "secondary_url",
                )
            }
            content["items"] = [
                {
                    key: item.get(key, "")
                    for key in (
                        "eyebrow",
                        "title",
                        "subtitle",
                        "description",
                        "meta",
                        "image",
                        "image_alt",
                        "icon",
                        "link_label",
                        "link_url",
                    )
                }
                for item in item_formset.cleaned_data
                if item and not item.get("DELETE", False)
                and any(
                    item.get(key)
                    for key in (
                        "eyebrow",
                        "title",
                        "subtitle",
                        "description",
                        "meta",
                        "image",
                        "icon",
                        "link_label",
                        "link_url",
                    )
                )
            ]

            with transaction.atomic():
                section = HomepageSection.objects.select_for_update().get(
                    pk=section.pk
                )
                section.title = data["title"]
                section.section_type = data["section_type"]
                section.sort_order = data["sort_order"]
                section.is_enabled = data["is_enabled"]
                section.content = content
                section.updated_by = request.user
                section.save(
                    update_fields=[
                        "title",
                        "section_type",
                        "sort_order",
                        "is_enabled",
                        "content",
                        "updated_by",
                        "updated_at",
                    ]
                )
                _create_homepage_section_revision(
                    section,
                    request.user,
                    is_published=False,
                )

            messages.success(
                request,
                "تغییرات به‌عنوان پیش‌نویس ذخیره شد.",
            )
            return redirect(
                "feenet_content:section_edit",
                section_id=section.pk,
            )
    else:
        form = HomepageSectionForm(
            initial=_homepage_section_form_initial(section)
        )
        form.fields["section_key"].disabled = True
        item_formset = HomepageSectionItemFormSet(
            prefix="items",
            initial=_homepage_section_items(section),
        )

    context = studio_page_context()
    context.update({
        "active_section": "sections",
        "section": section,
        "form": form,
        "item_formset": item_formset,
        "page_title": "ویرایش سکشن صفحه اصلی",
        "is_new": False,
    })
    return render(
        request,
        "feenet_content/section_form.html",
        context,
    )


@login_required
@studio_required
@require_POST
def section_publish(request, section_id):
    with transaction.atomic():
        section = get_object_or_404(
            HomepageSection.objects.select_for_update().exclude(
                section_key="homepage_stats"
            ),
            pk=section_id,
        )

        if not isinstance(section.content, dict):
            messages.error(request, "محتوای سکشن معتبر نیست.")
            return redirect(
                "feenet_content:section_edit",
                section_id=section.pk,
            )

        section.is_enabled = True
        section.is_published = True
        section.published_at = timezone.now()
        section.updated_by = request.user
        section.save(
            update_fields=[
                "is_enabled",
                "is_published",
                "published_at",
                "updated_by",
                "updated_at",
            ]
        )
        _create_homepage_section_revision(
            section,
            request.user,
            is_published=True,
        )

    messages.success(request, "نسخه جدید سکشن منتشر شد.")
    return redirect(
        "feenet_content:section_edit",
        section_id=section.pk,
    )


@login_required
@studio_required
def section_revisions(request, section_id):
    section = get_object_or_404(
        HomepageSection.objects.exclude(section_key="homepage_stats"),
        pk=section_id,
    )
    revisions = section.revisions.select_related(
        "created_by"
    ).order_by("-revision_number")

    context = studio_page_context()
    context.update({
        "active_section": "sections",
        "section": section,
        "revisions": revisions,
    })
    return render(
        request,
        "feenet_content/section_revisions.html",
        context,
    )


@login_required
@studio_required
@require_POST
def section_restore_revision(request, section_id, revision_id):
    with transaction.atomic():
        section = get_object_or_404(
            HomepageSection.objects.select_for_update().exclude(
                section_key="homepage_stats"
            ),
            pk=section_id,
        )
        revision = get_object_or_404(
            ContentRevision,
            pk=revision_id,
            section=section,
        )

        section.title = revision.title
        section.section_type = revision.section_type
        section.content = revision.content
        section.sort_order = revision.sort_order
        section.is_enabled = revision.is_enabled
        section.updated_by = request.user
        section.save(
            update_fields=[
                "title",
                "section_type",
                "content",
                "sort_order",
                "is_enabled",
                "updated_by",
                "updated_at",
            ]
        )
        _create_homepage_section_revision(
            section,
            request.user,
            is_published=False,
        )

    messages.success(
        request,
        "نسخه انتخاب‌شده به‌عنوان پیش‌نویس بازیابی شد؛ انتشار فعلی تغییر نکرد.",
    )
    return redirect(
        "feenet_content:section_revisions",
        section_id=section.pk,
    )


# ============================================================
# Dedicated site footer editor
# ============================================================

FOOTER_SETTINGS_KEY = "main_footer"


def _footer_default_content():
    return {
        "brand_title": "FEE",
        "brand_description": "جایی برای تبدیل ایده به محصول واقعی.",
        "copyright_text": "© 2026 FEE",
        "bottom_text": "Built for makers.",
        "columns": [
            {
                "key": "fee",
                "title": "FEE",
                "sort_order": 0,
                "is_active": True,
            },
            {
                "key": "cooperation",
                "title": "همکاری",
                "sort_order": 1,
                "is_active": True,
            },
            {
                "key": "resources",
                "title": "منابع",
                "sort_order": 2,
                "is_active": True,
            },
            {
                "key": "account",
                "title": "حساب",
                "sort_order": 3,
                "is_active": True,
            },
        ],
        "links": [
            {"column_key": "fee", "title": "درباره ما", "url": "#about",
             "sort_order": 0, "is_active": True, "open_in_new_tab": False},
            {"column_key": "fee", "title": "اینجا کجاست؟", "url": "#",
             "sort_order": 1, "is_active": True, "open_in_new_tab": False},
            {"column_key": "fee", "title": "تماس با ما", "url": "#contact",
             "sort_order": 2, "is_active": True, "open_in_new_tab": False},

            {"column_key": "cooperation", "title": "کارگاه‌ها", "url": "#workshops",
             "sort_order": 0, "is_active": True, "open_in_new_tab": False},
            {"column_key": "cooperation", "title": "طراحان", "url": "#designers",
             "sort_order": 1, "is_active": True, "open_in_new_tab": False},
            {"column_key": "cooperation", "title": "مشاوران", "url": "#consultants",
             "sort_order": 2, "is_active": True, "open_in_new_tab": False},

            {"column_key": "resources", "title": "مجله", "url": "#",
             "sort_order": 0, "is_active": True, "open_in_new_tab": False},
            {"column_key": "resources", "title": "ابزارها", "url": "#tools",
             "sort_order": 1, "is_active": True, "open_in_new_tab": False},
            {"column_key": "resources", "title": "راهنما", "url": "#",
             "sort_order": 2, "is_active": True, "open_in_new_tab": False},
            {"column_key": "resources", "title": "وضعیت سرویس", "url": "/status/",
             "sort_order": 3, "is_active": True, "open_in_new_tab": False},

            {"column_key": "account", "title": "ورود", "url": "/workspace/",
             "sort_order": 0, "is_active": True, "open_in_new_tab": False},
            {"column_key": "account", "title": "Workspace", "url": "/workspace/",
             "sort_order": 1, "is_active": True, "open_in_new_tab": False},
            {"column_key": "account", "title": "ثبت‌نام", "url": "/accounts/register/",
             "sort_order": 2, "is_active": True, "open_in_new_tab": False},
        ],
    }


def _footer_content_dict(content):
    result = _footer_default_content()
    if isinstance(content, dict):
        result.update(content)
    if not isinstance(result.get("columns"), list):
        result["columns"] = []
    if not isinstance(result.get("links"), list):
        result["links"] = []
    return result


def _get_footer_settings():
    settings_obj, created = SiteFooterSettings.objects.get_or_create(
        key=FOOTER_SETTINGS_KEY,
        defaults={"draft_content": _footer_default_content()},
    )

    if (
        not created
        and not settings_obj.draft_content
        and not settings_obj.published_content
    ):
        settings_obj.draft_content = _footer_default_content()
        settings_obj.save(update_fields=["draft_content", "updated_at"])

    return settings_obj


def _footer_form_initial(content):
    content = _footer_content_dict(content)
    return {
        "brand_title": content.get("brand_title", "FEE"),
        "brand_description": content.get("brand_description", ""),
        "copyright_text": content.get("copyright_text", ""),
        "bottom_text": content.get("bottom_text", ""),
    }


def _footer_column_formset_initial(content):
    content = _footer_content_dict(content)
    return [
        {
            "key": item.get("key", ""),
            "title": item.get("title", ""),
            "sort_order": item.get("sort_order", index),
            "is_active": item.get("is_active", True),
        }
        for index, item in enumerate(content["columns"])
        if isinstance(item, dict)
    ]


def _footer_link_formset_initial(content):
    content = _footer_content_dict(content)
    return [
        {
            "column_key": item.get("column_key", ""),
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "sort_order": item.get("sort_order", index),
            "is_active": item.get("is_active", True),
            "open_in_new_tab": item.get("open_in_new_tab", False),
        }
        for index, item in enumerate(content["links"])
        if isinstance(item, dict)
    ]


def _footer_structure_error(content):
    if not isinstance(content, dict):
        return "ساختار تنظیمات فوتر معتبر نیست."

    columns = content.get("columns")
    links = content.get("links")

    if not isinstance(columns, list) or not 1 <= len(columns) <= 6:
        return "فوتر باید حداقل یک و حداکثر شش ستون داشته باشد."

    if not isinstance(links, list) or len(links) > 24:
        return "تعداد لینک‌های فوتر نمی‌تواند بیشتر از ۲۴ مورد باشد."

    column_keys = set()

    for column in columns:
        if not isinstance(column, dict):
            return "ساختار یکی از ستون‌های فوتر معتبر نیست."

        key = str(column.get("key") or "").strip()
        title = str(column.get("title") or "").strip()

        if (
            not key
            or not key.isascii()
            or not key.replace("-", "").replace("_", "").isalnum()
            or key in column_keys
        ):
            return "شناسه ستون‌ها باید معتبر و غیرتکراری باشد."

        if not title or len(title) > 100:
            return "عنوان یکی از ستون‌های فوتر معتبر نیست."

        column_keys.add(key)

    for link in links:
        if not isinstance(link, dict):
            return "ساختار یکی از لینک‌های فوتر معتبر نیست."

        column_key = str(link.get("column_key") or "").strip()
        title = str(link.get("title") or "").strip()
        url = str(link.get("url") or "").strip()

        if column_key not in column_keys:
            return "یکی از لینک‌ها به ستون معتبری متصل نیست."

        if not title or len(title) > 150:
            return "عنوان یکی از لینک‌های فوتر معتبر نیست."

        if not url:
            return "نشانی یکی از لینک‌های فوتر خالی است."

        try:
            SiteHeaderForm.validate_local_or_http_url(url)
        except Exception:
            return "نشانی یکی از لینک‌های فوتر معتبر نیست."

    if not str(content.get("brand_title") or "").strip():
        return "عنوان برند فوتر الزامی است."

    return ""


def _footer_content_from_forms(form, column_formset, link_formset):
    cleaned = form.cleaned_data
    columns = []
    links = []
    used_keys = set()

    for index, item in enumerate(column_formset.cleaned_data):
        if not item or item.get("DELETE"):
            continue

        title = (item.get("title") or "").strip()
        if not title:
            continue

        key = (item.get("key") or "").strip().lower()
        if not key:
            candidate_number = index + 1
            key = "column-{}".format(candidate_number)
            while key in used_keys:
                candidate_number += 1
                key = "column-{}".format(candidate_number)

        if key in used_keys:
            return None, "شناسه ستون‌ها نباید تکراری باشد."

        used_keys.add(key)
        columns.append({
            "key": key,
            "title": title,
            "sort_order": (
                item.get("sort_order")
                if item.get("sort_order") is not None
                else index
            ),
            "is_active": bool(item.get("is_active")),
        })

    for index, item in enumerate(link_formset.cleaned_data):
        if not item or item.get("DELETE"):
            continue

        title = (item.get("title") or "").strip()
        url = (item.get("url") or "").strip()
        column_key = (item.get("column_key") or "").strip().lower()

        if not title and not url and not column_key:
            continue

        links.append({
            "column_key": column_key,
            "title": title,
            "url": url,
            "sort_order": (
                item.get("sort_order")
                if item.get("sort_order") is not None
                else index
            ),
            "is_active": bool(item.get("is_active")),
            "open_in_new_tab": bool(item.get("open_in_new_tab")),
        })

    columns.sort(key=lambda item: item["sort_order"])
    links.sort(key=lambda item: (item["column_key"], item["sort_order"]))

    content = {
        "brand_title": cleaned["brand_title"].strip(),
        "brand_description": cleaned.get("brand_description", "").strip(),
        "copyright_text": cleaned.get("copyright_text", "").strip(),
        "bottom_text": cleaned.get("bottom_text", "").strip(),
        "columns": columns,
        "links": links,
    }

    error = _footer_structure_error(content)
    if error:
        return None, error

    return content, ""


def _footer_snapshot_error(content):
    if not isinstance(content, dict):
        return "ساختار تنظیمات فوتر معتبر نیست."

    form = SiteFooterForm(data=_footer_form_initial(content))
    if not form.is_valid():
        return "اطلاعات برند فوتر معتبر نیست."

    return _footer_structure_error(content)


@studio_required
def footer_manage(request):
    settings_obj = _get_footer_settings()
    current_content = _footer_content_dict(settings_obj.draft_content)
    column_choices = [
        (str(item.get("key") or ""), str(item.get("title") or ""))
        for item in current_content.get("columns", [])
        if item.get("key") and item.get("title")
    ]

    if request.method == "POST":
        form = SiteFooterForm(request.POST)
        column_formset = FooterColumnFormSet(
            request.POST, prefix="columns"
        )
        link_formset = FooterLinkFormSet(
            request.POST,
            prefix="links",
            form_kwargs={"column_choices": column_choices},
        )

        form_valid = form.is_valid()
        columns_valid = column_formset.is_valid()
        links_valid = link_formset.is_valid()

        if form_valid and columns_valid and links_valid:
            content, error = _footer_content_from_forms(
                form, column_formset, link_formset
            )

            if error:
                messages.error(request, error)
            else:
                with transaction.atomic():
                    locked_settings = SiteFooterSettings.objects.select_for_update().get(
                        pk=settings_obj.pk
                    )
                    locked_settings.draft_content = content
                    locked_settings.updated_by = request.user
                    locked_settings.save(update_fields=[
                        "draft_content", "updated_by", "updated_at"
                    ])

                messages.success(request, "پیش‌نویس فوتر ذخیره شد.")
                return redirect("feenet_content:footer_manage")
    else:
        form = SiteFooterForm(
            initial=_footer_form_initial(current_content)
        )
        column_formset = FooterColumnFormSet(
            initial=_footer_column_formset_initial(current_content),
            prefix="columns",
        )
        link_formset = FooterLinkFormSet(
            initial=_footer_link_formset_initial(current_content),
            prefix="links",
            form_kwargs={"column_choices": column_choices},
        )

    settings_obj.refresh_from_db()
    latest_revision = settings_obj.revisions.select_related(
        "created_by"
    ).first()

    return render(
        request,
        "feenet_content/footer_manage.html",
        studio_page_context({
            "active_section": "footer",
            "form": form,
            "column_formset": column_formset,
            "link_formset": link_formset,
            "footer_settings": settings_obj,
            "latest_revision": latest_revision,
            "published_revision": settings_obj.published_revision,
            "has_published_footer": bool(settings_obj.published_revision_id),
        })
    )


@studio_required
@require_POST
def footer_publish(request):
    settings_obj = _get_footer_settings()

    with transaction.atomic():
        locked_settings = SiteFooterSettings.objects.select_for_update().get(
            pk=settings_obj.pk
        )
        snapshot = copy.deepcopy(
            _footer_content_dict(locked_settings.draft_content)
        )

        error = _footer_snapshot_error(snapshot)
        if error:
            messages.error(request, error)
            return redirect("feenet_content:footer_manage")

        revision_number = (
            locked_settings.revisions.aggregate(
                value=Max("revision_number")
            )["value"] or 0
        ) + 1

        published_at = timezone.now()
        revision = FooterRevision.objects.create(
            settings=locked_settings,
            revision_number=revision_number,
            snapshot=snapshot,
            created_by=request.user,
            published_at=published_at,
        )

        locked_settings.published_content = snapshot
        locked_settings.published_revision = revision
        locked_settings.published_at = published_at
        locked_settings.updated_by = request.user
        locked_settings.save(update_fields=[
            "published_content",
            "published_revision",
            "published_at",
            "updated_by",
            "updated_at",
        ])

    messages.success(request, "نسخه فوتر با موفقیت منتشر شد.")
    return redirect("feenet_content:footer_manage")


@studio_required
def footer_revisions(request):
    settings_obj = _get_footer_settings()
    revisions = settings_obj.revisions.select_related(
        "created_by"
    ).all()

    return render(
        request,
        "feenet_content/footer_revisions.html",
        studio_page_context({
            "active_section": "footer",
            "footer_settings": settings_obj,
            "revisions": revisions,
            "footer_manage_url": reverse("feenet_content:footer_manage"),
        })
    )


@studio_required
@require_POST
def footer_restore_revision(request, revision_id):
    settings_obj = _get_footer_settings()
    revision = get_object_or_404(
        FooterRevision,
        pk=revision_id,
        settings=settings_obj,
    )

    snapshot = copy.deepcopy(revision.snapshot)
    error = _footer_snapshot_error(snapshot)

    if error:
        messages.error(
            request,
            "این نسخه قابل بازگردانی نیست: {}".format(error)
        )
        return redirect("feenet_content:footer_revisions")

    with transaction.atomic():
        locked_settings = SiteFooterSettings.objects.select_for_update().get(
            pk=settings_obj.pk
        )
        locked_settings.draft_content = snapshot
        locked_settings.updated_by = request.user
        locked_settings.save(update_fields=[
            "draft_content",
            "updated_by",
            "updated_at",
        ])

    messages.success(
        request,
        "نسخه انتخاب‌شده به پیش‌نویس بازگردانی شد؛ برای اعمال عمومی باید آن را منتشر کنید."
    )
    return redirect("feenet_content:footer_manage")
