"""Reusable authorization mixins for class-based views."""

from __future__ import annotations

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied


class CapabilityRequiredMixin(LoginRequiredMixin):
    """
    Require the logged-in user to hold one or more capabilities.

    Set ``required_capability`` (a single capability) or ``required_capabilities``
    (an iterable). By default *all* listed capabilities are required; set
    ``require_all = False`` to require any one of them.

    Unauthenticated users are redirected to login (via LoginRequiredMixin);
    authenticated-but-unauthorized users get a 403 — we never silently redirect
    them, so missing permissions are obvious rather than confusing.
    """

    required_capability: str | None = None
    required_capabilities: tuple[str, ...] = ()
    require_all: bool = True

    def get_required_capabilities(self) -> tuple[str, ...]:
        caps: list[str] = []
        if self.required_capability:
            caps.append(self.required_capability)
        caps.extend(self.required_capabilities)
        return tuple(caps)

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        required = self.get_required_capabilities()
        if required:
            checker = all if self.require_all else any
            if not checker(request.user.has_capability(c) for c in required):
                raise PermissionDenied(
                    "You do not have permission to access this page."
                )
        return super().dispatch(request, *args, **kwargs)
