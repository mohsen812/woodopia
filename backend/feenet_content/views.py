from functools import wraps
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.db import transaction
from django.core.paginator import Paginator
from django.db.models import Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    ContentPageForm,
    HomepageStatsForm,
    MediaAssetMetadataForm,
    MediaAssetUploadForm,
)
from .models import (
    ContentPage,
    ContentRevision,
    HomepageSection,
    MediaAsset,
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
    return render(
        request,
        "feenet_content/dashboard.html",
        {
            "active_workspace_label": "مدیریت محتوای FEENET",
            "workspace_account_url": "/users/account/?next=/studio/",
        },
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
