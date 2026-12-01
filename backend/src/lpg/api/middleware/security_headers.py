"""Security response headers for every API response (OWASP Secure Headers).

The JSON API never needs to be framed, sniffed or cached by shared caches, so
these are applied unconditionally. Responses that set their own value (for
example a download that wants caching) keep it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.datastructures import MutableHeaders

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Message, Receive, Scope, Send


#: What a JSON API response may load or run: nothing. A browser that is
#: tricked into rendering an API response as a page (an error body, a download
#: opened inline) then runs no script from it and cannot be framed. The Swagger
#: UI and ReDoc pages (non-production only) need scripts and are left out.
_API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
_DOCS_SUFFIXES = ("/docs", "/redoc", "/docs/oauth2-redirect")


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, *, hsts: bool) -> None:
        self.app = app
        self._hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        is_docs_page = str(scope.get("path", "")).endswith(_DOCS_SUFFIXES)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "no-referrer")
                headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
                headers.setdefault("Cache-Control", "no-store")
                if not is_docs_page:
                    headers.setdefault("Content-Security-Policy", _API_CSP)
                if self._hsts:
                    headers.setdefault(
                        "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
                    )
            await send(message)

        await self.app(scope, receive, send_with_headers)
