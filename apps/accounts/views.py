from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.utils.translation import gettext as _
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordChangeView,
)
from django.db.models import Q
from django.urls import reverse_lazy
from django.views.generic import (
    CreateView,
    DetailView,
    ListView,
    TemplateView,
    UpdateView,
)

from .audit import log_action
from .forms import LoginForm, ProfileForm, UserCreateForm, UserUpdateForm
from .mixins import CapabilityRequiredMixin
from .models import AuditLog, User
from .permissions import Capability


class AppLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


class AppLogoutView(LogoutView):
    pass


class ProfileView(LoginRequiredMixin, UpdateView):
    """Let any signed-in employee maintain their own contact details."""

    model = User
    form_class = ProfileForm
    template_name = "accounts/profile.html"
    success_url = reverse_lazy("accounts:profile")

    def get_object(self, queryset=None):
        return self.request.user

    def form_valid(self, form):
        messages.success(self.request, _("Your profile has been updated."))
        return super().form_valid(form)


class AppPasswordChangeView(LoginRequiredMixin, PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:profile")

    def form_valid(self, form):
        response = super().form_valid(form)
        # Keep the user logged in with the new password hash.
        update_session_auth_hash(self.request, form.user)
        log_action(
            AuditLog.Action.UPDATE,
            request=self.request,
            target=f"user:{self.request.user.username}",
            detail="Password changed.",
        )
        messages.success(self.request, _("Your password has been changed."))
        return response


# --- User administration ---------------------------------------------------
class UserListView(CapabilityRequiredMixin, ListView):
    required_capability = Capability.MANAGE_USERS
    model = User
    template_name = "accounts/user_list.html"
    context_object_name = "users"
    paginate_by = 25

    def get_queryset(self):
        qs = User.objects.all().order_by("username")
        search = self.request.GET.get("q", "").strip()
        if search:
            qs = qs.filter(
                Q(username__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(email__icontains=search)
            )
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["search"] = self.request.GET.get("q", "")
        return ctx


class UserCreateView(CapabilityRequiredMixin, CreateView):
    required_capability = Capability.MANAGE_USERS
    model = User
    form_class = UserCreateForm
    template_name = "accounts/user_form.html"
    success_url = reverse_lazy("accounts:user_list")

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            AuditLog.Action.CREATE,
            request=self.request,
            target=f"user:{self.object.username}",
            detail=f"Created account with role {self.object.get_role_display()}.",
        )
        messages.success(self.request, _("User “%(u)s” created.") % {"u": self.object.username})
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = _("Add employee")
        return ctx


class UserUpdateView(CapabilityRequiredMixin, UpdateView):
    required_capability = Capability.MANAGE_USERS
    model = User
    form_class = UserUpdateForm
    template_name = "accounts/user_form.html"
    success_url = reverse_lazy("accounts:user_list")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["current_user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            AuditLog.Action.UPDATE,
            request=self.request,
            target=f"user:{self.object.username}",
            detail="Updated account details.",
        )
        messages.success(self.request, _("User “%(u)s” updated.") % {"u": self.object.username})
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = _("Edit %(u)s") % {"u": self.object.username}
        return ctx


class UserDetailView(CapabilityRequiredMixin, DetailView):
    required_capability = Capability.MANAGE_USERS
    model = User
    template_name = "accounts/user_detail.html"
    context_object_name = "target_user"


# --- Audit log -------------------------------------------------------------
class AuditLogView(CapabilityRequiredMixin, ListView):
    required_capability = Capability.VIEW_AUDIT_LOG
    model = AuditLog
    template_name = "accounts/audit_log.html"
    context_object_name = "entries"
    paginate_by = 50

    def get_queryset(self):
        qs = AuditLog.objects.select_related("actor")
        action = self.request.GET.get("action", "").strip()
        if action:
            qs = qs.filter(action=action)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["action_choices"] = AuditLog.Action.choices
        ctx["selected_action"] = self.request.GET.get("action", "")
        return ctx


class LockoutView(TemplateView):
    """Rendered by django-axes when an account/IP is locked out."""

    template_name = "accounts/lockout.html"
