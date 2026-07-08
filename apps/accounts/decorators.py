"""Function-based-view equivalents of the capability mixins."""

from __future__ import annotations

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def capability_required(*capabilities, require_all=True):
    """Decorator enforcing that the user holds the given capabilities.

    Anonymous users are redirected to the login page; authenticated users
    lacking the capability receive a 403.
    """

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            checker = all if require_all else any
            if capabilities and not checker(
                request.user.has_capability(c) for c in capabilities
            ):
                raise PermissionDenied("Insufficient permissions.")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
