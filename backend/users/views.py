from django.conf import settings
import uuid

from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import (
    LoginView,
    PasswordResetView,
    PasswordResetDoneView,
    PasswordResetConfirmView,
    PasswordResetCompleteView,
)
from django.contrib import messages
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST
from django.utils.decorators import method_decorator

from organizations.models import Membership, Organization, OrganizationRole
from .forms import CustomerRegistrationForm, UserLoginForm
from .account_forms import CustomerProfileForm, ProfileAvatarForm
from .models import User
from .services import get_user_landing_page
from workspace.services import (
    get_active_membership,
    set_active_membership,
    get_workspace_for_membership,
)


def _auth_rate_key(scope, value):
    import hashlib
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return "feemaas:auth:{}:{}".format(scope, digest)


def _rate_count(key, window):
    if cache.add(key, 1, timeout=window):
        return 1
    try:
        return cache.incr(key)
    except ValueError:
        cache.add(key, 1, timeout=window)
        return 1


def _client_ip(request):
    return request.META.get("REMOTE_ADDR", "unknown")


def _create_customer_account(request, form):
    data = form.cleaned_data
    email = data["email"]

    try:
        with transaction.atomic():
            username_base = email[:120]
            username = username_base

            while User.objects.filter(username=username).exists():
                username = "{}-{}".format(
                    username_base[:130],
                    uuid.uuid4().hex[:12],
                )

            user = User(
                username=username,
                email=email,
                first_name=data["first_name"].strip(),
                last_name=data["last_name"].strip(),
                is_active=True,
            )
            user.set_password(data["password1"])
            user.save()

            organization = Organization.objects.create(
                name="Account",
                organization_type="customer",
                legal_type="individual",
                status="active",
                owner=user,
            )
            organization.name = organization.account_code
            organization.save(update_fields=["name"])

            owner_role = OrganizationRole.objects.filter(
                name="owner"
            ).first()

            Membership.objects.create(
                user=user,
                organization=organization,
                role="owner",
                role_fk=owner_role,
                status="active",
            )

    except IntegrityError:
        form.add_error(
            "email",
            "ساخت حساب با این اطلاعات ممکن نشد. ایمیل را بررسی کنید.",
        )
        return None

    return user


class UserLoginView(LoginView):
    template_name = "users/login.html"
    authentication_form = UserLoginForm

    def _login_rate_key(self):
        identifier = (self.request.POST.get("username") or "").strip().lower()
        value = "{}|{}".format(identifier, _client_ip(self.request))
        return _auth_rate_key("login", value)

    def form_valid(self, form):
        cache.delete(self._login_rate_key())
        response = super().form_valid(form)
        if form.cleaned_data.get("remember_me"):
            self.request.session.set_expiry(60 * 60 * 24 * 30)
        else:
            self.request.session.set_expiry(0)
        return response

    def form_invalid(self, form):
        if form.cleaned_data.get("username") or self.request.POST.get("username"):
            _rate_count(self._login_rate_key(), 15 * 60)
        return super().form_invalid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        if "register_form" not in context:
            context["register_form"] = CustomerRegistrationForm()

        default_mode = (
            "register"
            if self.request.resolver_match and self.request.resolver_match.url_name == "register"
            else "login"
        )
        context["active_panel"] = self.request.GET.get("mode", default_mode)
        return context

    @method_decorator(sensitive_post_parameters("password", "password1", "password2"))
    def post(self, request, *args, **kwargs):
        if request.POST.get("auth_action") != "register":
            key = self._login_rate_key()
            if cache.get(key, 0) >= 10:
                return HttpResponse(
                    "تعداد تلاش‌های ورود بیش از حد مجاز است. ۱۵ دقیقه بعد دوباره تلاش کنید.",
                    status=429,
                )

        if request.POST.get("auth_action") == "register":
            if request.user.is_authenticated:
                return redirect(get_user_landing_page(request.user))

            if request.POST.get("website", "").strip():
                return HttpResponseBadRequest("درخواست نامعتبر است.")

            signup_key = _auth_rate_key("signup", _client_ip(request))
            if cache.get(signup_key, 0) >= 5:
                return HttpResponse(
                    "تعداد درخواست‌های ثبت‌نام بیش از حد مجاز است. یک ساعت بعد دوباره تلاش کنید.",
                    status=429,
                )
            _rate_count(signup_key, 60 * 60)

            register_form = CustomerRegistrationForm(request.POST)

            if register_form.is_valid():
                user = _create_customer_account(request, register_form)

                if user is not None:
                    login(
                        request,
                        user,
                        backend=settings.AUTHENTICATION_BACKENDS[0],
                    )
                    return redirect(get_user_landing_page(user))

            login_form = self.get_form()
            context = self.get_context_data(
                form=login_form,
                register_form=register_form,
            )
            context["active_panel"] = "register"
            return self.render_to_response(context)

        return super().post(request, *args, **kwargs)

    def get_success_url(self):
        if self.request.user.groups.filter(
            name="FEENET Studio"
        ).exists():
            return "/studio/"

        if self.request.user.groups.filter(
            name="FEEMAAS Operations"
        ).exists():
            return "/operations/"

        return get_user_landing_page(self.request.user)


@sensitive_post_parameters("password1", "password2")
def customer_register(request):
    if request.user.is_authenticated:
        return redirect(get_user_landing_page(request.user))

    if request.method == "POST":
        if request.POST.get("website", "").strip():
            return HttpResponseBadRequest("درخواست نامعتبر است.")

        signup_key = _auth_rate_key("signup", _client_ip(request))
        if cache.get(signup_key, 0) >= 5:
            return HttpResponse(
                "تعداد درخواست‌های ثبت‌نام بیش از حد مجاز است. یک ساعت بعد دوباره تلاش کنید.",
                status=429,
            )
        _rate_count(signup_key, 60 * 60)

        form = CustomerRegistrationForm(request.POST)

        if form.is_valid():
            user = _create_customer_account(request, form)

            if user is not None:
                login(
                    request,
                    user,
                    backend=settings.AUTHENTICATION_BACKENDS[0],
                )
                return redirect(get_user_landing_page(user))
    else:
        form = CustomerRegistrationForm()

    return render(
        request,
        "users/login.html",
        {
            "form": UserLoginForm(request=request),
            "register_form": form,
            "active_panel": "register",
        },
    )


class FEEMAASPasswordResetView(PasswordResetView):
    template_name = "users/password_reset_form.html"
    email_template_name = "users/password_reset_email.txt"
    subject_template_name = "users/password_reset_subject.txt"
    success_url = reverse_lazy("password_reset_done")


class FEEMAASPasswordResetDoneView(PasswordResetDoneView):
    template_name = "users/password_reset_done.html"


class FEEMAASPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = "users/password_reset_confirm.html"
    success_url = reverse_lazy("password_reset_complete")


class FEEMAASPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = "users/password_reset_complete.html"





def _get_password_change_form(user, data=None):
    form = PasswordChangeForm(user=user, data=data)
    form.fields["old_password"].label = "رمز عبور فعلی"
    form.fields["new_password1"].label = "رمز عبور جدید"
    form.fields["new_password2"].label = "تکرار رمز عبور جدید"
    return form


def _get_account_return_url(request):
    candidate = request.GET.get("next", "")
    if not url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return "/workspace/"
    path = candidate.split("?", 1)[0].rstrip("/")
    if path not in {"/studio", "/workspace", "/operations"}:
        return "/workspace/"
    return path + "/"


def _get_account_form_redirect(request):
    candidate = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return "/users/account/"
    if candidate.split("?", 1)[0].rstrip("/") != "/users/account":
        return "/users/account/"
    return candidate


@login_required
def customer_account(request):
    from organizations.models import Membership
    from workspace.services import (
        get_active_membership,
        get_workspace_for_membership,
    )

    active_workspace_label = "محیط کاری"
    membership = get_active_membership(request)

    if membership:
        workspace = get_workspace_for_membership(membership)
        workspace_type = workspace.get("workspace")
        labels = {
            "customer": "مشتری",
            "consultant": "مشاور",
            "workshop": "کارگاه",
            "designer": "طراح",
        }
        active_workspace_label = labels.get(
            workspace_type,
            workspace_type or "محیط کاری",
        )

        organization_name = workspace.get("organization_name")
        if organization_name:
            active_workspace_label = "{} · {}".format(
                active_workspace_label,
                organization_name,
            )

    context = {
        "profile_form": CustomerProfileForm(instance=request.user),
        "password_form": _get_password_change_form(request.user),
        "account_memberships": (
            Membership.objects.filter(
                user=request.user,
                status="active",
            )
            .select_related("organization", "role_fk")
            .order_by("organization__name")
        ),
        "active_workspace_label": active_workspace_label,
        "active_membership_id": membership.pk if membership else None,
        "account_return_url": _get_account_return_url(request),
    }

    return render(request, "users/account.html", context)


@login_required
@require_POST
def customer_profile_update(request):
    form = CustomerProfileForm(
        request.POST,
        instance=request.user,
    )

    if form.is_valid():
        form.save()
        messages.success(
            request,
            "اطلاعات حساب با موفقیت ذخیره شد.",
        )
    else:
        for field_name, errors in form.errors.items():
            if field_name in form.fields:
                label = form.fields[field_name].label or field_name
            else:
                label = "اطلاعات حساب"

            for error in errors:
                messages.error(request, f"{label}: {error}")

    return redirect(_get_account_form_redirect(request))



@login_required
@require_POST
def customer_avatar_update(request):
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = "/users/account/"

    if next_url.split("?", 1)[0].rstrip("/") == "/workspace/switch":
        next_url = "/workspace/"

    if request.user.is_staff or request.user.is_superuser:
        return HttpResponseForbidden("Avatar update is not available here.")

    membership = get_active_membership(request)

    if membership is None:
        active_memberships = list(
            Membership.objects.filter(
                user=request.user,
                status="active",
            ).select_related("organization", "role_fk")[:2]
        )

        if len(active_memberships) == 1:
            membership = active_memberships[0]
            set_active_membership(request, membership)
        elif len(active_memberships) > 1:
            messages.info(
                request,
                "ابتدا محیط کاری موردنظر را انتخاب کنید.",
            )
            return redirect("/workspace/")
        else:
            messages.error(
                request,
                "برای تغییر تصویر، حساب شما باید محیط کاری فعال داشته باشد.",
            )
            return redirect("/workspace/")

    workspace = get_workspace_for_membership(membership)
    workspace_type = workspace.get("workspace")
    role = membership.role_fk.name if membership.role_fk else membership.role

    if workspace_type == "customer":
        target = request.user
        field_name = "avatar"

    elif workspace_type == "workshop":
        can_manage_logo = (
            membership.organization.owner_id == request.user.id
            or role in ("owner", "manager")
        )
        if not can_manage_logo:
            return HttpResponseForbidden(
                "You do not have permission to change the workshop logo."
            )
        target = membership.organization
        field_name = "logo"

    elif workspace_type in ("consultant", "designer"):
        target = membership
        field_name = "workspace_avatar"

    else:
        return HttpResponseForbidden(
            "Avatar update is not supported for this workspace."
        )

    old_field = getattr(target, field_name)
    old_name = old_field.name if old_field else ""
    storage = old_field.storage

    if request.POST.get("action") == "delete":
        if not old_name:
            messages.info(request, "تصویری برای حذف وجود ندارد.")
            return redirect(next_url)

        setattr(target, field_name, None)
        target.save(update_fields=[field_name])
        storage.delete(old_name)
        messages.success(request, "تصویر محیط کاری حذف شد.")
        return redirect(next_url)

    form = ProfileAvatarForm(request.POST, request.FILES)
    if not form.is_valid():
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect(next_url)

    uploaded_image = form.cleaned_data["avatar"]
    target_field = getattr(target, field_name)
    target_field.save(uploaded_image.name, uploaded_image, save=False)
    target.save(update_fields=[field_name])

    new_name = getattr(target, field_name).name
    if old_name and old_name != new_name:
        storage.delete(old_name)

    if workspace_type == "workshop":
        messages.success(request, "لوگوی کارگاه با موفقیت به‌روزرسانی شد.")
    else:
        messages.success(request, "تصویر محیط کاری با موفقیت به‌روزرسانی شد.")

    return redirect(next_url)


@login_required
@require_POST
@sensitive_post_parameters("old_password", "new_password1", "new_password2")
def customer_password_change(request):
    form = _get_password_change_form(request.user, request.POST)

    if form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(
            request,
            "رمز عبور با موفقیت تغییر کرد.",
        )
    else:
        for field_name, errors in form.errors.items():
            if field_name in form.fields:
                label = form.fields[field_name].label or field_name
            else:
                label = "تغییر رمز عبور"

            for error in errors:
                messages.error(request, f"{label}: {error}")

    return redirect(_get_account_form_redirect(request))
