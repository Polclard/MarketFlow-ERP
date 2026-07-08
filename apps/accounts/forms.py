from django import forms
from django.contrib.auth.forms import (
    AuthenticationForm,
    UserCreationForm,
)
from django.utils.translation import gettext_lazy as _

from .models import User
from .permissions import Role


class StyledFormMixin:
    """Apply a consistent CSS class to every widget for our custom styling."""

    def _style_widgets(self):
        for field in self.fields.values():
            widget = field.widget
            css = widget.attrs.get("class", "")
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs["class"] = (css + " form-check").strip()
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                widget.attrs["class"] = (css + " form-select").strip()
            else:
                widget.attrs["class"] = (css + " form-input").strip()


class LoginForm(StyledFormMixin, AuthenticationForm):
    """Login form. Authentication runs through django-axes' backend."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"autofocus": True, "autocomplete": "username"}
        )
        self.fields["password"].widget.attrs.update({"autocomplete": "current-password"})
        self._style_widgets()


class UserCreateForm(StyledFormMixin, UserCreationForm):
    """Create an employee account (used by user administrators)."""

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "phone", "role"]
        labels = {
            "email": _("Email"),
            "phone": _("Phone"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True
        self._style_widgets()


class UserUpdateForm(StyledFormMixin, forms.ModelForm):
    """Edit an existing employee account (never edits the password here)."""

    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "phone",
            "role",
            "is_active",
        ]
        labels = {
            "email": _("Email"),
            "phone": _("Phone"),
            "is_active": _("Active"),
        }
        help_texts = {
            "is_active": _("Deactivate instead of deleting to preserve sales history."),
        }

    def __init__(self, *args, current_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.current_user = current_user
        self.fields["email"].required = True
        self._style_widgets()

    def clean_is_active(self):
        """Prevent an administrator from deactivating their own account."""
        is_active = self.cleaned_data["is_active"]
        if (
            self.current_user is not None
            and self.instance.pk == self.current_user.pk
            and not is_active
        ):
            raise forms.ValidationError(_("You cannot deactivate your own account."))
        return is_active

    def clean_role(self):
        """Prevent an administrator from demoting themselves out of Owner."""
        role = self.cleaned_data["role"]
        if (
            self.current_user is not None
            and self.instance.pk == self.current_user.pk
            and self.instance.role == Role.OWNER
            and role != Role.OWNER
        ):
            raise forms.ValidationError(_("You cannot change your own Owner role."))
        return role


class ProfileForm(StyledFormMixin, forms.ModelForm):
    """Self-service profile editing (no role / activation control)."""

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "phone"]
        labels = {
            "email": _("Email"),
            "phone": _("Phone"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True
        self._style_widgets()
