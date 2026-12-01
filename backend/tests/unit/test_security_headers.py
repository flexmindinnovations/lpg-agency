"""Security response headers on API responses (OWASP Secure Headers)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from httpx import ASGITransport, AsyncClient

from lpg.api.middleware.security_headers import SecurityHeadersMiddleware


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware, hsts=True)

    @app.get("/thing")
    async def thing() -> dict[str, int]:
        return {"a": 1}

    @app.get("/docs")
    async def docs() -> PlainTextResponse:
        return PlainTextResponse("docs page")

    @app.get("/file")
    async def file() -> PlainTextResponse:
        return PlainTextResponse("x", headers={"Content-Security-Policy": "sandbox"})

    return app


@pytest.mark.asyncio
async def test_api_responses_carry_a_locked_down_policy() -> None:
    async with AsyncClient(transport=ASGITransport(app=_app()), base_url="http://t") as client:
        response = await client.get("/thing")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cache-Control"] == "no-store"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert "max-age=" in response.headers["Strict-Transport-Security"]


@pytest.mark.asyncio
async def test_a_response_that_sets_its_own_policy_keeps_it() -> None:
    async with AsyncClient(transport=ASGITransport(app=_app()), base_url="http://t") as client:
        response = await client.get("/file")
    assert response.headers["Content-Security-Policy"] == "sandbox"


@pytest.mark.asyncio
async def test_documentation_pages_are_not_given_the_script_blocking_policy() -> None:
    async with AsyncClient(transport=ASGITransport(app=_app()), base_url="http://t") as client:
        response = await client.get("/docs")
    assert "Content-Security-Policy" not in response.headers
