from django import forms

from .models import User


class CustomerProfileForm(forms.ModelForm):
    username = forms.CharField(
        required=False,
        label="نام کاربری",
        widget=forms.TextInput(
            attrs={
                "autocomplete": "username",
                "dir": "ltr",
                "placeholder": "username",
            }
        ),
    )

    class Meta:
        model = User
        fields = (
            "first_name",
            "last_name",
            "username",
            "email",
            "phone",
        )
        labels = {
            "first_name": "نام",
            "last_name": "نام خانوادگی",
            "username": "نام کاربری",
            "email": "ایمیل",
            "phone": "شماره تلفن",
        }
        widgets = {
            "first_name": forms.TextInput(
                attrs={"autocomplete": "given-name"}
            ),
            "last_name": forms.TextInput(
                attrs={"autocomplete": "family-name"}
            ),
            "username": forms.TextInput(
                attrs={
                    "autocomplete": "username",
                    "dir": "ltr",
                    "placeholder": "username",
                }
            ),
            "email": forms.EmailInput(
                attrs={"autocomplete": "email", "dir": "ltr"}
            ),
            "phone": forms.TextInput(
                attrs={"autocomplete": "tel", "dir": "ltr"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.original_email = (
            (self.instance.email or "").strip().lower()
        )

    def clean_username(self):
        username = (self.cleaned_data.get("username") or "").strip()

        if not username:
            return self.instance.username

        duplicates = User.objects.filter(
            username__iexact=username
        ).exclude(pk=self.instance.pk)

        if duplicates.exists():
            raise forms.ValidationError(
                "این نام کاربری قبلاً انتخاب شده است."
            )

        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        duplicates = User.objects.filter(
            email__iexact=email
        ).exclude(pk=self.instance.pk)

        if duplicates.exists():
            raise forms.ValidationError(
                "این ایمیل قبلاً برای حساب دیگری ثبت شده است."
            )

        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        new_email = user.email.strip().lower()

        if new_email != self.original_email:
            user.is_email_verified = False

        user.email = new_email

        if commit:
            user.save()

        return user



class ProfileAvatarForm(forms.Form):
    avatar = forms.ImageField(
        required=True,
        error_messages={
            "required": "ابتدا یک تصویر برای بارگذاری انتخاب کنید.",
            "invalid_image": "فایل انتخاب‌شده یک تصویر معتبر نیست.",
        },
    )

    def clean_avatar(self):
        image = self.cleaned_data["avatar"]

        if image.size > 5 * 1024 * 1024:
            raise forms.ValidationError(
                "حجم تصویر نباید بیشتر از ۵ مگابایت باشد."
            )

        image_format = getattr(image.image, "format", None)
        extensions = {
            "JPEG": ".jpg",
            "PNG": ".png",
            "WEBP": ".webp",
        }

        if image_format not in extensions:
            raise forms.ValidationError(
                "فقط تصاویر JPEG، PNG و WebP مجاز هستند."
            )

        image.name = "avatar" + extensions[image_format]
        return image
