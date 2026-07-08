"""Custom security middleware."""

from __future__ import annotations

import secrets


class ContentSecurityPolicyMiddleware:
    """
    Emit a strict, nonce-based Content-Security-Policy on every response.

    The main application ships **zero** inline scripts and styles — everything
    lives in static files served from the same origin — so it runs under a
    tight policy that blocks all cross-origin and inline script/style, defeating
    most reflected/stored XSS and clickjacking. A per-request nonce is still
    exposed as ``request.csp_nonce`` for the rare inline block we might add.

    Django's admin (a superuser-only tool) uses some inline styles, so it gets a
    slightly relaxed policy scoped to ``/admin/`` paths only.
    """

    HEADER = "Content-Security-Policy"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        nonce = secrets.token_urlsafe(16)
        request.csp_nonce = nonce

        response = self.get_response(request)

        if self.HEADER not in response:
            if request.path.startswith("/admin/"):
                response[self.HEADER] = self._admin_policy()
            else:
                response[self.HEADER] = self._app_policy(nonce)
        return response

    @staticmethod
    def _app_policy(nonce: str) -> str:
        directives = [
            "default-src 'self'",
            f"script-src 'self' 'nonce-{nonce}'",
            f"style-src 'self' 'nonce-{nonce}'",
            "img-src 'self' data:",
            "font-src 'self'",
            "connect-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
        return "; ".join(directives)

    @staticmethod
    def _admin_policy() -> str:
        # The Django admin relies on some inline styles; scripts remain 'self'.
        directives = [
            "default-src 'self'",
            "script-src 'self'",
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data:",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
        return "; ".join(directives)
