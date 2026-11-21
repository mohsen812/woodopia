from uuid import uuid4

from django import forms
from django.utils.text import slugify

from pathlib import Path

from PIL import Image, UnidentifiedImageError

from .models import ContentPage, MediaAsset


class ContentPageForm(forms.ModelForm):
    class Meta:
        model = ContentPage
        fields = [
            "title",
            "slug",
            "summary",
            "body",
            "html_content",
            "css_content",
            "js_content",
            "seo_title",
            "seo_description",
        ]
        labels = {
            "title": "عنوان صفحه",
            "slug": "آدرس صفحه (Slug)",
            "summary": "خلاصه صفحه",
            "body": "متن و محتوای صفحه",
            "html_content": "کد HTML",
            "css_content": "کد CSS",
            "js_content": "کد JavaScript",
            "seo_title": "عنوان سئو",
            "seo_description": "توضیحات سئو",
        }
        widgets = {
            "title": forms.TextInput(attrs={
                "placeholder": "مثلاً درباره FEENET",
                "autocomplete": "off",
            }),
            "slug": forms.TextInput(attrs={
                "placeholder": "about-feenet",
                "dir": "ltr",
                "autocomplete": "off",
            }),
            "summary": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "توضیح کوتاه درباره این صفحه",
            }),
            "body": forms.Textarea(attrs={
                "rows": 16,
                "placeholder": "محتوای صفحه را اینجا وارد کن...",
            }),
            "html_content": forms.Textarea(attrs={
                "rows": 18,
                "dir": "ltr",
                "spellcheck": "false",
                "placeholder": "<section>...</section>",
            }),
            "css_content": forms.Textarea(attrs={
                "rows": 14,
                "dir": "ltr",
                "spellcheck": "false",
                "placeholder": "/* CSS */",
            }),
            "js_content": forms.Textarea(attrs={
                "rows": 14,
                "dir": "ltr",
                "spellcheck": "false",
                "placeholder": "// JavaScript",
            }),
            "seo_title": forms.TextInput(attrs={
                "placeholder": "عنوان مناسب برای موتورهای جست‌وجو",
            }),
            "seo_description": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "توضیحات کوتاه برای نتایج جست‌وجو",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False

    def clean_slug(self):
        slug = (self.cleaned_data.get("slug") or "").strip()

        if not slug:
            base = slugify(self.cleaned_data.get("title", "")) or "page"
            slug = "{}-{}".format(base, uuid4().hex[:8])

        return slug


class MediaAssetUploadForm(forms.ModelForm):
    MAX_FILE_SIZE = 10 * 1024 * 1024

    class Meta:
        model = MediaAsset
        fields = ["file", "title", "alt_text", "caption", "description"]
        labels = {
            "file": "انتخاب فایل",
            "title": "عنوان رسانه",
            "alt_text": "متن جایگزین تصویر",
            "caption": "کپشن",
            "description": "توضیحات",
        }
        widgets = {
            "file": forms.ClearableFileInput(attrs={
                "accept": ".jpg,.jpeg,.png,.webp,.gif,.pdf",
            }),
            "title": forms.TextInput(attrs={
                "placeholder": "عنوان فایل در کتابخانه رسانه",
            }),
            "alt_text": forms.TextInput(attrs={
                "placeholder": "توضیح کوتاه برای دسترس‌پذیری تصویر",
            }),
            "caption": forms.Textarea(attrs={"rows": 2}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_file(self):
        uploaded = self.cleaned_data.get("file")
        if not uploaded:
            raise forms.ValidationError("انتخاب فایل الزامی است.")

        if uploaded.size > self.MAX_FILE_SIZE:
            raise forms.ValidationError("حجم فایل نباید بیشتر از ۱۰ مگابایت باشد.")

        extension = Path(uploaded.name).suffix.lower()
        allowed_images = {
            ".jpg": "JPEG",
            ".jpeg": "JPEG",
            ".png": "PNG",
            ".webp": "WEBP",
            ".gif": "GIF",
        }

        uploaded.seek(0)
        header = uploaded.read(8)
        uploaded.seek(0)

        if extension == ".pdf":
            if not header.startswith(b"%PDF-"):
                raise forms.ValidationError("محتوای فایل با فرمت PDF مطابقت ندارد.")
            return uploaded

        expected_format = allowed_images.get(extension)
        if not expected_format:
            raise forms.ValidationError(
                "فقط تصاویر JPG، PNG، WEBP، GIF و فایل PDF مجاز هستند."
            )

        try:
            image = Image.open(uploaded)
            actual_format = image.format
            image.verify()
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
            raise forms.ValidationError("فایل تصویر معتبر یا سالم نیست.")
        finally:
            uploaded.seek(0)

        if actual_format != expected_format:
            raise forms.ValidationError(
                "محتوای تصویر با پسوند فایل مطابقت ندارد."
            )

        return uploaded


class MediaAssetMetadataForm(forms.ModelForm):
    class Meta:
        model = MediaAsset
        fields = ["title", "alt_text", "caption", "description"]
        labels = {
            "title": "عنوان رسانه",
            "alt_text": "متن جایگزین تصویر",
            "caption": "کپشن",
            "description": "توضیحات",
        }
        widgets = {
            "title": forms.TextInput(),
            "alt_text": forms.TextInput(),
            "caption": forms.Textarea(attrs={"rows": 3}),
            "description": forms.Textarea(attrs={"rows": 4}),
        }

class HomepageStatsForm(forms.Form):
    MAX_COUNT = 1_000_000_000

    project_count = forms.IntegerField(
        label="تعداد پروژه‌های ساخته‌شده",
        min_value=0,
        max_value=MAX_COUNT,
        widget=forms.NumberInput(attrs={
            "min": "0",
            "max": str(MAX_COUNT),
            "step": "1",
            "inputmode": "numeric",
        }),
        help_text="این مقدار به‌صورت دستی در صفحه اصلی نمایش داده می‌شود.",
    )

    designer_count = forms.IntegerField(
        label="تعداد طراحان",
        min_value=0,
        max_value=MAX_COUNT,
        widget=forms.NumberInput(attrs={
            "min": "0",
            "max": str(MAX_COUNT),
            "step": "1",
            "inputmode": "numeric",
        }),
        help_text="این مقدار به‌صورت دستی در صفحه اصلی نمایش داده می‌شود.",
    )
