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
    MediaAssetMetadataForm,
    MediaAssetUploadForm,
)
from .models import ContentPage, MediaAsset, PageRevision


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
