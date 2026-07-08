"""Audit logging for authentication events."""

from __future__ import annotations

from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.dispatch import receiver

from .audit import log_action
from .models import AuditLog


@receiver(user_logged_in)
def _on_login(sender, request, user, **kwargs):
    log_action(AuditLog.Action.LOGIN, actor=user, request=request,
               target=user.get_username())


@receiver(user_logged_out)
def _on_logout(sender, request, user, **kwargs):
    if user is not None:
        log_action(AuditLog.Action.LOGOUT, actor=user, request=request,
                   target=user.get_username())


@receiver(user_login_failed)
def _on_login_failed(sender, credentials, request=None, **kwargs):
    username = credentials.get("username", "") if credentials else ""
    log_action(
        AuditLog.Action.LOGIN_FAILED,
        actor=None,
        request=request,
        target=username,
        detail="Invalid credentials.",
    )
