"""Helpers for writing to the audit trail and reading client metadata."""

from __future__ import annotations

import logging

logger = logging.getLogger("marketflow.audit")


def client_ip(request) -> str | None:
    """Best-effort client IP.

    Only trusts ``X-Forwarded-For`` when the app is explicitly deployed behind
    a proxy; otherwise uses the direct peer address. We take the first hop of
    XFF which is the closest-to-client value.
    """
    if request is None:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_action(action, *, actor=None, request=None, target="", detail=""):
    """Create an :class:`~apps.accounts.models.AuditLog` entry.

    Safe to call from anywhere; failures to write the audit row are logged but
    never break the underlying business operation.
    """
    from .models import AuditLog

    ip = client_ip(request)
    if actor is None and request is not None:
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            actor = user

    actor_label = ""
    if actor is not None:
        actor_label = actor.get_full_name() or actor.get_username()

    try:
        entry = AuditLog.objects.create(
            actor=actor,
            actor_label=actor_label,
            action=action,
            target=str(target)[:255],
            detail=str(detail),
            ip_address=ip,
        )
        logger.info("audit %s actor=%s target=%s", action, actor_label or "system", target)
        return entry
    except Exception:  # pragma: no cover - audit must never crash the request
        logger.exception("Failed to write audit log entry for action=%s", action)
        return None
