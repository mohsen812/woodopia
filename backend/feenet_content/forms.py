from uuid import uuid4

from django import forms
from django.db.models import Q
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


class HomepageSectionForm(forms.Form):
    SECTION_TYPES = [
        ("hero", "بخش معرفی اصلی"),
        ("rich_text", "متن و تصویر"),
        ("process", "مراحل کار"),
        ("cards", "مجموعه کارت‌ها"),
        ("cta", "دعوت به اقدام"),
        ("custom", "سایر بخش‌ها"),
    ]

    section_key = forms.SlugField(
        label="شناسه سکشن",
        max_length=100,
        help_text="شناسه یکتا و انگلیسی؛ مانند projects یا workshops.",
    )
    title = forms.CharField(
        label="عنوان مدیریتی سکشن",
        max_length=255,
        required=False,
    )
    section_type = forms.ChoiceField(
        label="نوع سکشن",
        choices=SECTION_TYPES,
    )
    sort_order = forms.IntegerField(
        label="ترتیب نمایش",
        min_value=0,
        max_value=100000,
        initial=0,
    )
    is_enabled = forms.BooleanField(
        label="سکشن فعال باشد",
        required=False,
        initial=True,
    )

    eyebrow = forms.CharField(
        label="برچسب کوچک بالای عنوان",
        max_length=255,
        required=False,
    )
    heading = forms.CharField(
        label="عنوان اصلی",
        max_length=500,
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    lead = forms.CharField(
        label="زیرعنوان",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    body = forms.CharField(
        label="متن توضیحات",
        required=False,
        widget=forms.Textarea(attrs={"rows": 5}),
    )
    image = forms.CharField(
        label="مسیر تصویر",
        max_length=500,
        required=False,
        widget=forms.TextInput(attrs={"dir": "ltr"}),
    )
    image_alt = forms.CharField(
        label="متن جایگزین تصویر",
        max_length=255,
        required=False,
    )
    primary_label = forms.CharField(
        label="متن دکمه اصلی",
        max_length=150,
        required=False,
    )
    primary_url = forms.CharField(
        label="لینک دکمه اصلی",
        max_length=500,
        required=False,
        widget=forms.TextInput(attrs={"dir": "ltr"}),
    )
    secondary_label = forms.CharField(
        label="متن دکمه دوم",
        max_length=150,
        required=False,
    )
    secondary_url = forms.CharField(
        label="لینک دکمه دوم",
        max_length=500,
        required=False,
        widget=forms.TextInput(attrs={"dir": "ltr"}),
    )

    def clean_section_key(self):
        value = self.cleaned_data["section_key"].strip().lower()
        if value == "homepage_stats":
            raise forms.ValidationError(
                "مدیریت آمار صفحه اصلی در بخش اختصاصی آمار انجام می‌شود."
            )
        return value


class HomepageSectionItemForm(forms.Form):
    eyebrow = forms.CharField(
        label="برچسب",
        max_length=150,
        required=False,
    )
    title = forms.CharField(
        label="عنوان آیتم",
        max_length=255,
        required=False,
    )
    subtitle = forms.CharField(
        label="زیرعنوان",
        max_length=255,
        required=False,
    )
    description = forms.CharField(
        label="توضیحات",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    meta = forms.CharField(
        label="اطلاعات تکمیلی",
        max_length=255,
        required=False,
    )
    image = forms.CharField(
        label="مسیر تصویر",
        max_length=500,
        required=False,
        widget=forms.TextInput(attrs={"dir": "ltr"}),
    )
    image_alt = forms.CharField(
        label="متن جایگزین تصویر",
        max_length=255,
        required=False,
    )
    icon = forms.CharField(
        label="آیکون",
        max_length=100,
        required=False,
    )
    link_label = forms.CharField(
        label="متن لینک",
        max_length=150,
        required=False,
    )
    link_url = forms.CharField(
        label="آدرس لینک",
        max_length=500,
        required=False,
        widget=forms.TextInput(attrs={"dir": "ltr"}),
    )


HomepageSectionItemFormSet = forms.formset_factory(
    HomepageSectionItemForm,
    extra=1,
    can_delete=True,
    max_num=100,
    validate_max=True,
)



class HomepageHeroForm(forms.Form):
    kicker = forms.CharField(
        label="برچسب بالای عنوان",
        max_length=150,
    )
    heading_first = forms.CharField(
        label="خط اول عنوان",
        max_length=255,
    )
    heading_second = forms.CharField(
        label="خط دوم عنوان",
        max_length=255,
    )
    description = forms.CharField(
        label="توضیحات اصلی",
        widget=forms.Textarea(attrs={"rows": 4}),
    )
    primary_label = forms.CharField(
        label="متن دکمه اصلی",
        max_length=150,
    )
    primary_url = forms.CharField(
        label="لینک دکمه اصلی",
        max_length=500,
        widget=forms.TextInput(attrs={"dir": "ltr"}),
    )
    secondary_label = forms.CharField(
        label="متن دکمه دوم",
        max_length=150,
    )
    secondary_url = forms.CharField(
        label="لینک دکمه دوم",
        max_length=500,
        widget=forms.TextInput(attrs={"dir": "ltr"}),
    )
    image_asset = forms.ModelChoiceField(
        label="تصویر Hero از کتابخانه رسانه",
        queryset=MediaAsset.objects.none(),
        required=False,
        empty_label="استفاده از تصویر پیش‌فرض سایت",
    )
    image_alt = forms.CharField(
        label="متن جایگزین تصویر",
        max_length=255,
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        image_extensions = (
            ".jpg", ".jpeg", ".png", ".webp", ".gif"
        )
        image_query = Q()
        for extension in image_extensions:
            image_query |= Q(file__iendswith=extension)

        self.fields["image_asset"].queryset = (
            MediaAsset.objects.filter(image_query).order_by("-created_at")
        )

    def _validate_cta_url(self, field_name):
        value = self.cleaned_data[field_name].strip()

        if not (
            value.startswith("/")
            and not value.startswith("//")
            or value.startswith("#")
            or value.startswith("https://")
            or value.startswith("http://")
        ):
            raise forms.ValidationError(
                "لینک باید یک مسیر داخلی، شناسه بخش یا آدرس HTTP/HTTPS معتبر باشد."
            )

        return value

    def clean_primary_url(self):
        return self._validate_cta_url("primary_url")

    def clean_secondary_url(self):
        return self._validate_cta_url("secondary_url")

class SiteHeaderForm(forms.Form):
    brand_title = forms.CharField(
        label="عنوان برند",
        max_length=100,
        widget=forms.TextInput(attrs={"placeholder": "FEENET"}),
    )
    logo_asset = forms.ModelChoiceField(
        label="لوگوی سربرگ از کتابخانه رسانه",
        queryset=MediaAsset.objects.none(),
        required=False,
        empty_label="استفاده از نشان متنی پیش‌فرض",
    )
    beta_enabled = forms.BooleanField(
        label="نمایش نشان بتا",
        required=False,
        initial=True,
    )
    beta_label = forms.CharField(
        label="متن نشان بتا",
        max_length=40,
        required=False,
        initial="نسخه بتا",
    )
    login_label = forms.CharField(
        label="متن دکمه ورود",
        max_length=80,
        initial="ورود / ثبت‌نام",
    )
    login_url = forms.CharField(
        label="آدرس دکمه ورود",
        max_length=500,
        initial="/users/login/",
        widget=forms.TextInput(attrs={"dir": "ltr"}),
    )
    mobile_menu_enabled = forms.BooleanField(
        label="فعال‌بودن دکمه منوی موبایل",
        required=False,
        initial=True,
    )
    mobile_menu_label = forms.CharField(
        label="عنوان دسترس‌پذیر منوی موبایل",
        max_length=80,
        required=False,
        initial="باز کردن منو",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        image_extensions = (".jpg", ".jpeg", ".png", ".webp", ".gif")
        image_query = Q()
        for extension in image_extensions:
            image_query |= Q(file__iendswith=extension)
        self.fields["logo_asset"].queryset = MediaAsset.objects.filter(
            image_query
        ).order_by("-created_at")

    @staticmethod
    def validate_local_or_http_url(value):
        value = (value or "").strip()
        if not (
            (value.startswith("/") and not value.startswith("//"))
            or value.startswith("#")
            or value.startswith("https://")
            or value.startswith("http://")
        ):
            raise forms.ValidationError(
                "آدرس باید مسیر داخلی، شناسه بخش یا نشانی HTTP/HTTPS باشد."
            )
        return value

    def clean_login_url(self):
        return self.validate_local_or_http_url(
            self.cleaned_data.get("login_url")
        )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("beta_enabled") and not cleaned.get("beta_label", "").strip():
            self.add_error("beta_label", "برای نشان بتا، متن آن را وارد کنید.")
        if cleaned.get("mobile_menu_enabled") and not cleaned.get("mobile_menu_label", "").strip():
            self.add_error(
                "mobile_menu_label",
                "برای دسترس‌پذیری، عنوان منوی موبایل الزامی است.",
            )
        return cleaned


class HeaderMenuItemForm(forms.Form):
    client_key = forms.CharField(
        label="شناسه داخلی آیتم",
        max_length=40,
        required=False,
        widget=forms.HiddenInput(),
    )
    parent_key = forms.CharField(
        label="شناسه والد برای زیرمنو",
        max_length=40,
        required=False,
        widget=forms.HiddenInput(),
    )
    title = forms.CharField(label="عنوان لینک", max_length=150)
    url = forms.CharField(
        label="آدرس لینک",
        max_length=500,
        required=False,
        widget=forms.TextInput(attrs={"dir": "ltr"}),
    )
    page = forms.ModelChoiceField(
        label="یا انتخاب صفحه داخلی",
        queryset=ContentPage.objects.filter(status="published").order_by("title"),
        required=False,
        empty_label="بدون انتخاب صفحه",
    )
    sort_order = forms.IntegerField(
        label="ترتیب نمایش",
        min_value=0,
        max_value=100000,
        required=False,
        initial=0,
    )
    is_active = forms.BooleanField(
        label="لینک فعال باشد",
        required=False,
        initial=True,
    )
    open_in_new_tab = forms.BooleanField(
        label="بازشدن در زبانه جدید",
        required=False,
    )

    def clean_url(self):
        value = (self.cleaned_data.get("url") or "").strip()
        if value:
            return SiteHeaderForm.validate_local_or_http_url(value)
        return value

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("url") and not cleaned.get("page"):
            raise forms.ValidationError(
                "برای هر لینک، آدرس یا یک صفحه داخلی انتخاب کنید."
            )
        if cleaned.get("url") and cleaned.get("page"):
            raise forms.ValidationError(
                "برای مقصد لینک، فقط آدرس یا صفحه داخلی را انتخاب کنید."
            )
        return cleaned


HeaderMenuItemFormSet = forms.formset_factory(
    HeaderMenuItemForm,
    extra=1,
    can_delete=True,
    max_num=30,
    validate_max=True,
)


# ---------------------------------------------------------------------
# Site Footer CMS
# ---------------------------------------------------------------------

class SiteFooterForm(forms.Form):
    brand_title = forms.CharField(
        label="عنوان برند",
        max_length=100,
        initial="FEE",
    )
    brand_description = forms.CharField(
        label="توضیحات برند",
        max_length=500,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    copyright_text = forms.CharField(
        label="متن کپی‌رایت",
        max_length=150,
        required=False,
    )
    bottom_text = forms.CharField(
        label="متن پایانی فوتر",
        max_length=200,
        required=False,
    )


class FooterColumnForm(forms.Form):
    key = forms.CharField(
        max_length=40,
        required=False,
        widget=forms.HiddenInput(),
    )
    title = forms.CharField(
        label="عنوان ستون",
        max_length=100,
    )
    sort_order = forms.IntegerField(
        label="ترتیب نمایش",
        min_value=0,
        max_value=100000,
        required=False,
        initial=0,
    )
    is_active = forms.BooleanField(
        label="نمایش ستون",
        required=False,
        initial=True,
    )

    def clean_key(self):
        value = (self.cleaned_data.get("key") or "").strip().lower()
        if value and not value.replace("-", "").replace("_", "").isalnum():
            raise forms.ValidationError("شناسه ستون معتبر نیست.")
        return value


class FooterLinkForm(forms.Form):
    column_key = forms.ChoiceField(
        label="ستون مقصد",
        choices=[("", "انتخاب ستون")],
    )

    def __init__(self, *args, **kwargs):
        column_choices = kwargs.pop("column_choices", [])
        super().__init__(*args, **kwargs)
        self.fields["column_key"].choices = [
            ("", "انتخاب ستون")
        ] + list(column_choices)
    title = forms.CharField(
        label="عنوان لینک",
        max_length=150,
    )
    url = forms.CharField(
        label="آدرس لینک",
        max_length=500,
        widget=forms.TextInput(attrs={"dir": "ltr"}),
    )
    sort_order = forms.IntegerField(
        label="ترتیب نمایش",
        min_value=0,
        max_value=100000,
        required=False,
        initial=0,
    )
    is_active = forms.BooleanField(
        label="لینک فعال باشد",
        required=False,
        initial=True,
    )
    open_in_new_tab = forms.BooleanField(
        label="بازشدن در زبانه جدید",
        required=False,
    )

    def clean_column_key(self):
        value = (self.cleaned_data.get("column_key") or "").strip().lower()
        if not value or not value.replace("-", "").replace("_", "").isalnum():
            raise forms.ValidationError("ستون مقصد لینک معتبر نیست.")
        return value

    def clean_url(self):
        value = (self.cleaned_data.get("url") or "").strip()
        return SiteHeaderForm.validate_local_or_http_url(value)


FooterColumnFormSet = forms.formset_factory(
    FooterColumnForm,
    extra=1,
    can_delete=True,
    max_num=6,
    validate_max=True,
)

FooterLinkFormSet = forms.formset_factory(
    FooterLinkForm,
    extra=1,
    can_delete=True,
    max_num=24,
    validate_max=True,
)
