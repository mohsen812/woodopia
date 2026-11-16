from uuid import uuid4

from django import forms
from django.utils.text import slugify

from .models import ContentPage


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
