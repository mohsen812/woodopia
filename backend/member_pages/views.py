import logging
import warnings

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.utils import timezone
from urllib.parse import urlsplit
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import render
from pathlib import PurePosixPath
import os
from PIL import Image, UnidentifiedImageError
from django.urls import reverse
from rest_framework.parsers import MultiPartParser, FormParser

from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from organizations.models import Membership

from .models import MemberPage, MemberPageAsset, MemberPageLink
from .services import (
    can_manage_member_page,
    get_manageable_membership,
    validate_member_page_slug,
)
from .sanitizers import sanitize_member_css, sanitize_member_html


PAGE_FIELDS = {
    "display_name": 160,
    "headline": 200,
    "intro": None,
    "html_content": None,
    "css_content": None,
    "seo_title": 160,
    "seo_description": 320,
}

BOOLEAN_FIELDS = {
    "html_enabled",
    "css_enabled",
    "use_default_template",
}


def serialize_page(page):
    return {
        "id": page.pk,
        "slug": page.slug,
        "public_url": "/{}".format(page.slug),
        "status": page.status,
        "display_name": page.display_name,
        "headline": page.headline,
        "intro": page.intro,
        "html_content": page.html_content,
        "css_content": page.css_content,
        "html_enabled": page.html_enabled,
        "css_enabled": page.css_enabled,
        "use_default_template": page.use_default_template,
        "template_config": page.template_config,
        "seo_title": page.seo_title,
        "seo_description": page.seo_description,
        "links": [_member_page_link_data(link) for link in page.links.all()],
        "updated_at": page.updated_at.isoformat(),
    }


class MemberPageManageView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        membership = get_manageable_membership(request)

        if membership is None:
            return Response(
                {"detail": "برای این بخش دسترسی ندارید یا محیط کاری فعالی انتخاب نشده است."},
                status=status.HTTP_403_FORBIDDEN,
            )

        page = MemberPage.objects.filter(membership=membership).first()

        if page is None:
            return Response({"has_page": False, "page": None})

        return Response({
            "has_page": True,
            "page": serialize_page(page),
        })

    def put(self, request):
        membership = get_manageable_membership(request)

        if membership is None:
            return Response(
                {"detail": "برای این بخش دسترسی ندارید یا محیط کاری فعالی انتخاب نشده است."},
                status=status.HTTP_403_FORBIDDEN,
            )

        data = request.data

        allowed_fields = set(PAGE_FIELDS) | BOOLEAN_FIELDS | {"slug", "template_config"}
        unknown_fields = set(data.keys()) - allowed_fields

        if unknown_fields:
            return Response(
                {"detail": "فیلدهای غیرمجاز ارسال شده‌اند.", "fields": sorted(unknown_fields)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            try:
                membership = (
                    Membership.objects
                    .select_for_update()
                    .get(
                        pk=membership.pk,
                        user=request.user,
                        status="active",
                    )
                )
            except Membership.DoesNotExist:
                return Response(
                    {"detail": "عضویت فعال شما دیگر معتبر نیست."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            if not can_manage_member_page(membership):
                return Response(
                    {"detail": "عضویت فعال شما مجوز مدیریت این صفحه را ندارد."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            page = (
                MemberPage.objects
                .select_for_update()
                .filter(membership=membership)
                .first()
            )

            if page and page.status == "published":
                return Response(
                    {"detail": "برای ویرایش امن، ابتدا صفحه منتشرشده را موقتاً غیرفعال کنید."},
                    status=status.HTTP_409_CONFLICT,
                )

            slug = data.get("slug", page.slug if page else "")
            try:
                slug = validate_member_page_slug(slug, current_page=page)
            except ValidationError as exc:
                return Response(
                    {"errors": exc.messages},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            values = {}

            for field, max_length in PAGE_FIELDS.items():
                if field not in data:
                    continue

                value = data[field]

                if not isinstance(value, str):
                    return Response(
                        {"detail": "مقدار فیلد {} باید متن باشد.".format(field)},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                if max_length and len(value) > max_length:
                    return Response(
                        {"detail": "طول فیلد {} بیش از حد مجاز است.".format(field)},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                try:
                    if field == "html_content":
                        value = sanitize_member_html(value)
                    elif field == "css_content":
                        value = sanitize_member_css(value)
                except ValueError as exc:
                    return Response(
                        {"detail": str(exc)},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                values[field] = value

            for field in BOOLEAN_FIELDS:
                if field not in data:
                    continue

                if not isinstance(data[field], bool):
                    return Response(
                        {"detail": "مقدار فیلد {} باید true یا false باشد.".format(field)},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                values[field] = data[field]

            if "template_config" in data:
                if not isinstance(data["template_config"], dict):
                    return Response(
                        {"detail": "template_config باید یک شیء JSON باشد."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                values["template_config"] = data["template_config"]

            if page is None:
                page = MemberPage(
                    membership=membership,
                    slug=slug,
                    status="draft",
                )
            else:
                page.slug = slug

            for field, value in values.items():
                setattr(page, field, value)

            page.save()

        return Response({
            "has_page": True,
            "page": serialize_page(page),
            "message": "پیش‌نویس با موفقیت ذخیره شد.",
        })



def public_member_page(request, slug):
    page = (
        MemberPage.objects
        .select_related("membership__organization")
        .prefetch_related("links")
        .filter(slug=slug)
        .first()
    )

    if page is None:
        from feenet_content.views import public_page as cms_public_page
        return cms_public_page(request, slug)

    if page.status == "draft":
        raise Http404

    custom_html = ""
    custom_css = ""

    try:
        if page.html_enabled and page.html_content:
            custom_html = sanitize_member_html(page.html_content)
    except ValueError:
        logging.warning("Ignoring invalid legacy custom HTML for member page %s", page.pk)

    try:
        if page.css_enabled and page.css_content:
            custom_css = sanitize_member_css(page.css_content)
    except ValueError:
        logging.warning("Ignoring invalid legacy custom CSS for member page %s", page.pk)

    return render(
        request,
        "member_pages/public_page.html",
        {"page": page, "custom_html": custom_html, "custom_css": custom_css},
    )



def public_member_media(request, file_path):
    allowed_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".pdf": "application/pdf",
    }

    relative_path = PurePosixPath(file_path)

    if (
        not file_path.startswith("member_pages/")
        or "\\" in file_path
        or ".." in relative_path.parts
        or not relative_path.name
    ):
        raise Http404

    content_type = allowed_types.get(relative_path.suffix.lower())
    if not content_type:
        raise Http404

    file_field = None

    page = MemberPage.objects.filter(
        status="published",
        logo=file_path,
    ).first()

    if page is not None:
        file_field = page.logo
    else:
        page = MemberPage.objects.filter(
            status="published",
            resume=file_path,
        ).first()

        if page is not None:
            file_field = page.resume

    if file_field is None:
        asset = (
            MemberPageAsset.objects
            .select_related("page")
            .filter(
                file=file_path,
                page__status="published",
            )
            .first()
        )

        if asset is not None:
            file_field = asset.file

    if file_field is None:
        raise Http404

    try:
        file_handle = file_field.open("rb")
    except (OSError, ValueError):
        raise Http404

    response = FileResponse(file_handle, content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    return response


MEMBER_PAGE_MAX_FILE_SIZE = 10 * 1024 * 1024
MEMBER_PAGE_MAX_ASSETS = 10

MEMBER_PAGE_IMAGE_FORMATS = {
    ".jpg": ("JPEG", "image/jpeg"),
    ".jpeg": ("JPEG", "image/jpeg"),
    ".png": ("PNG", "image/png"),
    ".webp": ("WEBP", "image/webp"),
    ".gif": ("GIF", "image/gif"),
}


logger = logging.getLogger(__name__)


def _safe_delete_member_page_file(storage, name):
    if not storage or not name:
        return

    try:
        storage.delete(name)
    except Exception:
        logger.exception(
            "Could not delete Member Page file from storage: %s",
            name,
        )


def _validate_member_page_upload(upload, kind):
    if upload.size > MEMBER_PAGE_MAX_FILE_SIZE:
        raise ValueError("حجم هر فایل نمی‌تواند بیشتر از ۱۰ مگابایت باشد.")

    original_name = os.path.basename(
        (upload.name or "").replace("\\", "/")
    )
    extension = os.path.splitext(original_name)[1].lower()

    if kind in ("resume", "asset") and extension == ".pdf":
        upload.seek(0)
        signature = upload.read(5)
        upload.seek(0)

        if signature != b"%PDF-":
            raise ValueError("محتوای فایل با فرمت PDF معتبر مطابقت ندارد.")

        return original_name[:255] or "document.pdf", "application/pdf"

    if kind == "resume":
        raise ValueError("فرمت رزومه باید PDF باشد.")

    allowed_extensions = set(MEMBER_PAGE_IMAGE_FORMATS)
    if kind == "logo":
        allowed_extensions.discard(".gif")

    if extension not in allowed_extensions:
        raise ValueError("فرمت فایل تصویر مجاز نیست.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            upload.seek(0)
            image = Image.open(upload)
            actual_format = image.format
            image.verify()
            upload.seek(0)
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        upload.seek(0)
        raise ValueError("محتوای فایل، تصویر معتبر یا در محدوده اندازه مجاز نیست.")

    expected_format, content_type = MEMBER_PAGE_IMAGE_FORMATS[extension]

    if actual_format != expected_format:
        raise ValueError("پسوند فایل با فرمت واقعی تصویر مطابقت ندارد.")

    return original_name[:255] or "image", content_type


def _member_page_file_data(page, kind, file_field, asset_id=None,
                           original_name=None, content_type=None,
                           size_bytes=None):
    if not file_field:
        return None

    data = {
        "kind": kind,
        "id": asset_id,
        "name": original_name or os.path.basename(file_field.name),
        "size_bytes": size_bytes,
        "content_type": content_type,
        "public_url": None,
    }

    if data["size_bytes"] is None:
        try:
            data["size_bytes"] = file_field.size
        except (OSError, ValueError):
            data["size_bytes"] = None

    if data["content_type"] is None:
        extension = os.path.splitext(file_field.name)[1].lower()
        data["content_type"] = (
            MEMBER_PAGE_IMAGE_FORMATS.get(extension, (None, None))[1]
            or ("application/pdf" if extension == ".pdf" else None)
        )

    if page.status == "published":
        data["public_url"] = reverse(
            "public_member_media",
            kwargs={"file_path": file_field.name},
        )

    return data


class MemberPageFilesView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        membership = get_manageable_membership(request)
        if membership is None:
            return Response(
                {"detail": "برای این بخش دسترسی ندارید یا محیط کاری فعالی انتخاب نشده است."},
                status=status.HTTP_403_FORBIDDEN,
            )

        page = MemberPage.objects.filter(membership=membership).first()
        if page is None:
            return Response(
                {"detail": "ابتدا صفحه اختصاصی خود را ایجاد کنید."},
                status=status.HTTP_404_NOT_FOUND,
            )

        logo = _member_page_file_data(page, "logo", page.logo)
        resume = _member_page_file_data(page, "resume", page.resume)

        assets = [
            _member_page_file_data(
                page,
                "asset",
                asset.file,
                asset_id=asset.pk,
                original_name=asset.original_name,
                content_type=asset.content_type,
                size_bytes=asset.size_bytes,
            )
            for asset in page.assets.all()
        ]

        return Response({
            "page_status": page.status,
            "max_asset_count": MEMBER_PAGE_MAX_ASSETS,
            "max_file_size_bytes": MEMBER_PAGE_MAX_FILE_SIZE,
            "logo": logo,
            "resume": resume,
            "assets": assets,
            "asset_count": len(assets),
        })

    def post(self, request):
        membership = get_manageable_membership(request)
        if membership is None:
            return Response(
                {"detail": "برای این بخش دسترسی ندارید یا محیط کاری فعالی انتخاب نشده است."},
                status=status.HTTP_403_FORBIDDEN,
            )

        kind = request.data.get("kind")
        upload = request.FILES.get("file")

        if kind not in ("logo", "resume", "asset"):
            return Response(
                {"detail": "نوع فایل باید logo، resume یا asset باشد."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if upload is None:
            return Response(
                {"detail": "فایل ارسال نشده است."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            safe_name, content_type = _validate_member_page_upload(
                upload,
                kind,
            )
        except ValueError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        created_files = []

        try:
            with transaction.atomic():
                locked_membership = (
                    Membership.objects
                    .select_for_update()
                    .get(
                        pk=membership.pk,
                        user=request.user,
                        status="active",
                    )
                )

                if not can_manage_member_page(locked_membership):
                    return Response(
                        {"detail": "عضویت فعال شما مجوز مدیریت این صفحه را ندارد."},
                        status=status.HTTP_403_FORBIDDEN,
                    )

                page = (
                    MemberPage.objects
                    .select_for_update()
                    .filter(membership=locked_membership)
                    .first()
                )

                if page is None:
                    return Response(
                        {"detail": "ابتدا صفحه اختصاصی خود را ایجاد کنید."},
                        status=status.HTTP_404_NOT_FOUND,
                    )

                if page.status == "published":
                    return Response(
                        {"detail": "برای تغییر فایل‌ها، ابتدا صفحه را غیرفعال کنید."},
                        status=status.HTTP_409_CONFLICT,
                    )

                if kind == "asset":
                    if page.assets.count() >= MEMBER_PAGE_MAX_ASSETS:
                        return Response(
                            {"detail": "حداکثر ۱۰ فایل برای هر صفحه مجاز است."},
                            status=status.HTTP_409_CONFLICT,
                        )

                    asset = MemberPageAsset(
                        page=page,
                        original_name=safe_name,
                        content_type=content_type,
                        size_bytes=upload.size,
                    )
                    asset.file.save(safe_name, upload, save=False)
                    created_files.append(
                        (asset.file.storage, asset.file.name)
                    )
                    asset.save()

                    result = _member_page_file_data(
                        page,
                        "asset",
                        asset.file,
                        asset_id=asset.pk,
                        original_name=asset.original_name,
                        content_type=asset.content_type,
                        size_bytes=asset.size_bytes,
                    )
                else:
                    old_field = getattr(page, kind)
                    old_name = old_field.name
                    old_storage = old_field.storage if old_name else None

                    new_field = getattr(page, kind)
                    new_field.save(safe_name, upload, save=False)
                    created_files.append(
                        (new_field.storage, new_field.name)
                    )
                    page.save(update_fields=[kind, "updated_at"])

                    if old_name and old_storage:
                        transaction.on_commit(
                            lambda storage=old_storage, name=old_name:
                                _safe_delete_member_page_file(storage, name)
                        )

                    result = _member_page_file_data(
                        page,
                        kind,
                        getattr(page, kind),
                        original_name=safe_name,
                        content_type=content_type,
                        size_bytes=upload.size,
                    )

            return Response(
                {"file": result, "message": "فایل با موفقیت ذخیره شد."},
                status=status.HTTP_201_CREATED,
            )

        except Membership.DoesNotExist:
            for storage, name in created_files:
                _safe_delete_member_page_file(storage, name)
            return Response(
                {"detail": "عضویت فعال شما دیگر معتبر نیست."},
                status=status.HTTP_403_FORBIDDEN,
            )
        except Exception:
            for storage, name in created_files:
                _safe_delete_member_page_file(storage, name)
            raise


class MemberPageFilePreviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, kind, asset_id=None):
        membership = get_manageable_membership(request)
        if membership is None:
            return Response(
                {"detail": "برای این بخش دسترسی ندارید یا محیط کاری فعالی انتخاب نشده است."},
                status=status.HTTP_403_FORBIDDEN,
            )

        page = MemberPage.objects.filter(membership=membership).first()
        if page is None:
            raise Http404

        if kind == "assets":
            if asset_id is None:
                raise Http404
            asset = MemberPageAsset.objects.filter(
                page=page, pk=asset_id
            ).first()
            if asset is None:
                raise Http404
            file_field = asset.file
            content_type = asset.content_type
        elif kind in ("logo", "resume") and asset_id is None:
            file_field = getattr(page, kind)
            if not file_field:
                raise Http404
            extension = os.path.splitext(file_field.name)[1].lower()
            content_type = {
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".png": "image/png",
                ".webp": "image/webp",
                ".gif": "image/gif",
                ".pdf": "application/pdf",
            }.get(extension)
        else:
            raise Http404

        allowed_types = {
            "image/jpeg", "image/png", "image/webp",
            "image/gif", "application/pdf",
        }
        if not content_type or content_type not in allowed_types:
            raise Http404

        try:
            file_handle = file_field.open("rb")
        except (OSError, ValueError):
            raise Http404

        response = FileResponse(
            file_handle,
            content_type=content_type,
            as_attachment=False,
            filename=os.path.basename(file_field.name),
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response


class MemberPageFileDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, kind, asset_id=None):
        membership = get_manageable_membership(request)
        if membership is None:
            return Response(
                {"detail": "برای این بخش دسترسی ندارید یا محیط کاری فعالی انتخاب نشده است."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if kind not in ("logo", "resume", "assets"):
            return Response(
                {"detail": "نوع فایل برای حذف معتبر نیست."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if kind == "assets" and asset_id is None:
            return Response(
                {"detail": "شناسه فایل الزامی است."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                locked_membership = (
                    Membership.objects
                    .select_for_update()
                    .get(
                        pk=membership.pk,
                        user=request.user,
                        status="active",
                    )
                )

                if not can_manage_member_page(locked_membership):
                    return Response(
                        {"detail": "عضویت فعال شما مجوز مدیریت این صفحه را ندارد."},
                        status=status.HTTP_403_FORBIDDEN,
                    )

                page = (
                    MemberPage.objects
                    .select_for_update()
                    .filter(membership=locked_membership)
                    .first()
                )

                if page is None:
                    return Response(
                        {"detail": "صفحه اختصاصی پیدا نشد."},
                        status=status.HTTP_404_NOT_FOUND,
                    )

                if page.status == "published":
                    return Response(
                        {"detail": "برای حذف فایل‌ها، ابتدا صفحه را غیرفعال کنید."},
                        status=status.HTTP_409_CONFLICT,
                    )

                if kind == "assets":
                    asset = (
                        MemberPageAsset.objects
                        .filter(page=page, pk=asset_id)
                        .first()
                    )
                    if asset is None:
                        return Response(
                            {"detail": "فایل موردنظر پیدا نشد."},
                            status=status.HTTP_404_NOT_FOUND,
                        )

                    storage = asset.file.storage
                    file_name = asset.file.name
                    asset.delete()
                else:
                    file_field = getattr(page, kind)
                    if not file_field:
                        return Response(
                            {"detail": "فایلی برای حذف وجود ندارد."},
                            status=status.HTTP_404_NOT_FOUND,
                        )

                    storage = file_field.storage
                    file_name = file_field.name
                    setattr(page, kind, "")
                    page.save(update_fields=[kind, "updated_at"])

                transaction.on_commit(
                    lambda storage=storage, name=file_name:
                        _safe_delete_member_page_file(storage, name)
                )

            return Response({"message": "فایل با موفقیت حذف شد."})

        except Membership.DoesNotExist:
            return Response(
                {"detail": "عضویت فعال شما دیگر معتبر نیست."},
                status=status.HTTP_403_FORBIDDEN,
            )



def _member_page_link_data(link):
    return {
        "id": link.pk,
        "link_type": link.link_type,
        "title": link.title,
        "url": link.url,
        "icon": link.icon,
        "color": link.color,
        "sort_order": link.sort_order,
        "is_enabled": link.is_enabled,
    }


def _validate_member_page_link_data(data, partial=False):
    allowed = {
        "link_type", "title", "url", "icon", "color",
        "sort_order", "is_enabled",
    }
    unknown = set(data.keys()) - allowed
    if unknown:
        raise ValueError("فیلدهای غیرمجاز: {}".format(", ".join(sorted(unknown))))

    if not partial:
        for required in ("title", "url"):
            if required not in data:
                raise ValueError("فیلد {} الزامی است.".format(required))

    values = {}
    limits = {"title": 100, "icon": 60, "color": 30}

    for field, limit in limits.items():
        if field not in data:
            continue
        value = data[field]
        if not isinstance(value, str):
            raise ValueError("مقدار {} باید متن باشد.".format(field))
        value = value.strip()
        if field == "title" and not value:
            raise ValueError("عنوان لینک نمی‌تواند خالی باشد.")
        if len(value) > limit:
            raise ValueError("طول {} بیش از حد مجاز است.".format(field))
        values[field] = value

    if "link_type" in data:
        value = data["link_type"]
        allowed_types = {item[0] for item in MemberPageLink.LINK_TYPES}
        if value not in allowed_types:
            raise ValueError("نوع لینک معتبر نیست.")
        values["link_type"] = value

    if "url" in data:
        value = data["url"]
        if not isinstance(value, str) or len(value) > 1000:
            raise ValueError("نشانی لینک معتبر نیست.")
        value = value.strip()
        parsed = urlsplit(value)
        try:
            URLValidator(schemes=["http", "https"])(value)
        except ValidationError:
            raise ValueError("نشانی لینک باید URL معتبر با http یا https باشد.")
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            raise ValueError("نشانی لینک باید با http یا https شروع شود.")
        values["url"] = value

    if "sort_order" in data:
        value = data["sort_order"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("ترتیب لینک باید عدد صحیح نامنفی باشد.")
        values["sort_order"] = value

    if "is_enabled" in data:
        value = data["is_enabled"]
        if not isinstance(value, bool):
            raise ValueError("is_enabled باید true یا false باشد.")
        values["is_enabled"] = value

    return values


def _get_locked_member_page(request):
    membership = get_manageable_membership(request)
    if membership is None:
        return None, Response(
            {"detail": "برای این بخش دسترسی ندارید یا محیط کاری فعالی انتخاب نشده است."},
            status=status.HTTP_403_FORBIDDEN,
        )

    try:
        locked_membership = (
            Membership.objects.select_for_update()
            .get(pk=membership.pk, user=request.user, status="active")
        )
    except Membership.DoesNotExist:
        return None, Response(
            {"detail": "عضویت فعال شما دیگر معتبر نیست."},
            status=status.HTTP_403_FORBIDDEN,
        )

    if not can_manage_member_page(locked_membership):
        return None, Response(
            {"detail": "عضویت فعال شما مجوز مدیریت این صفحه را ندارد."},
            status=status.HTTP_403_FORBIDDEN,
        )

    page = (
        MemberPage.objects.select_for_update()
        .select_related("membership__organization")
        .filter(membership=locked_membership)
        .first()
    )
    if page is None:
        return None, Response(
            {"detail": "ابتدا صفحه اختصاصی خود را ایجاد کنید."},
            status=status.HTTP_404_NOT_FOUND,
        )

    return page, None


class MemberPageLinksView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        membership = get_manageable_membership(request)
        if membership is None:
            return Response(
                {"detail": "برای این بخش دسترسی ندارید یا محیط کاری فعالی انتخاب نشده است."},
                status=status.HTTP_403_FORBIDDEN,
            )
        page = MemberPage.objects.filter(membership=membership).first()
        if page is None:
            return Response(
                {"detail": "ابتدا صفحه اختصاصی خود را ایجاد کنید."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response({"links": [
            _member_page_link_data(link) for link in page.links.all()
        ]})

    def post(self, request):
        try:
            values = _validate_member_page_link_data(request.data)
        except (ValueError, TypeError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            page, error = _get_locked_member_page(request)
            if error:
                return error
            if page.status == "published":
                return Response(
                    {"detail": "برای تغییر لینک‌ها، ابتدا صفحه را غیرفعال کنید."},
                    status=status.HTTP_409_CONFLICT,
                )
            link = MemberPageLink.objects.create(page=page, **values)

        return Response(
            {"link": _member_page_link_data(link), "message": "لینک ایجاد شد."},
            status=status.HTTP_201_CREATED,
        )


class MemberPageLinkDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_link(self, page, link_id):
        return MemberPageLink.objects.filter(page=page, pk=link_id).first()

    def put(self, request, link_id):
        return self._update(request, link_id, partial=False)

    def patch(self, request, link_id):
        return self._update(request, link_id, partial=True)

    def _update(self, request, link_id, partial):
        try:
            values = _validate_member_page_link_data(request.data, partial=partial)
        except (ValueError, TypeError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            page, error = _get_locked_member_page(request)
            if error:
                return error
            if page.status == "published":
                return Response(
                    {"detail": "برای تغییر لینک‌ها، ابتدا صفحه را غیرفعال کنید."},
                    status=status.HTTP_409_CONFLICT,
                )
            link = self._get_link(page, link_id)
            if link is None:
                return Response(
                    {"detail": "لینک موردنظر پیدا نشد."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            for field, value in values.items():
                setattr(link, field, value)
            link.save()

        return Response({"link": _member_page_link_data(link)})

    def delete(self, request, link_id):
        with transaction.atomic():
            page, error = _get_locked_member_page(request)
            if error:
                return error
            if page.status == "published":
                return Response(
                    {"detail": "برای حذف لینک‌ها، ابتدا صفحه را غیرفعال کنید."},
                    status=status.HTTP_409_CONFLICT,
                )
            link = self._get_link(page, link_id)
            if link is None:
                return Response(
                    {"detail": "لینک موردنظر پیدا نشد."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            link.delete()

        return Response({"message": "لینک حذف شد."})


class MemberPageStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, action):
        if action not in ("publish", "disable"):
            return Response(
                {"detail": "عملیات وضعیت معتبر نیست."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            page, error = _get_locked_member_page(request)
            if error:
                return error

            if action == "publish":
                if page.status == "published":
                    return Response({
                        "page": serialize_page(page),
                        "message": "صفحه از قبل منتشر شده است.",
                    })
                page.status = "published"
                page.published_at = timezone.now()
                page.save(update_fields=["status", "published_at", "updated_at"])
                message = "صفحه با موفقیت منتشر شد."
            else:
                if page.status != "published":
                    return Response(
                        {"detail": "فقط صفحه منتشرشده قابل غیرفعال‌سازی است."},
                        status=status.HTTP_409_CONFLICT,
                    )
                page.status = "disabled"
                page.save(update_fields=["status", "updated_at"])
                message = "صفحه موقتاً غیرفعال شد."

        return Response({"page": serialize_page(page), "message": message})
