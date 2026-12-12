"""Authenticated, read-only client for the TME v2 API."""

import asyncio
from decimal import Decimal
import json
import re
import time
from typing import Any

import httpx

from .config import Settings


class TMEError(RuntimeError):
    """A safe, actionable TME API error."""


class TMEClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None):
        self.settings = settings
        self.http = http or httpx.AsyncClient(base_url="https://api.tme.eu", timeout=20)
        self._owns_http = http is None
        self._token: str | None = None
        self._expires = 0.0
        self._auth_lock = asyncio.Lock()
        self._rate_lock = asyncio.Lock()
        self._last_request: dict[str, float] = {}

    async def close(self) -> None:
        if self._owns_http:
            await self.http.aclose()

    async def _pace(self, path: str) -> None:
        group = "data" if path == "/products/data" else "other"
        interval = 0.51 if group == "data" else 0.11
        async with self._rate_lock:
            delay = self._last_request.get(group, 0) + interval - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._last_request[group] = time.monotonic()

    def _error(self, response: httpx.Response) -> TMEError:
        try:
            data = response.json()
        except ValueError:
            data = {}
        code = data.get("code") if isinstance(data, dict) else None
        # Do not echo arbitrary response bodies or request URLs that might contain credentials.
        if not isinstance(code, str) or len(code) > 80 or not re.fullmatch(r"E_[A-Z0-9_]+", code):
            code = None
        suffix = f" ({code})" if code else ""
        details = []
        errors = data.get("error_data", []) if isinstance(data, dict) else []
        if isinstance(errors, list):
            for error in errors[:5]:
                if not isinstance(error, dict):
                    continue
                field, message = error.get("field"), error.get("message")
                if isinstance(field, str) and isinstance(message, str):
                    text = f"{field}: {message}"[:300]
                    for sensitive in (self.settings.token, self.settings.secret, self._token):
                        if sensitive:
                            text = text.replace(sensitive, "[redacted]")
                    details.append(" ".join(text.split()))
        detail = f": {'; '.join(details)}" if details else ""
        return TMEError(f"TME API request failed with HTTP {response.status_code}{suffix}{detail}")

    async def _access_token(self, *, force: bool = False) -> str:
        async with self._auth_lock:
            if not force and self._token and time.monotonic() < self._expires:
                return self._token
            await self._pace("/auth/token")
            try:
                response = await self.http.post(
                    "/auth/token",
                    auth=(self.settings.token, self.settings.secret),
                    data={"grant_type": "client_credentials"},
                )
            except httpx.RequestError as exc:
                raise TMEError(f"TME authentication connection failed ({type(exc).__name__})") from None
            if not response.is_success:
                raise self._error(response)
            try:
                data = response.json()
                token = data["access_token"]
                lifetime = float(data["expires_in"])
                if not isinstance(token, str) or not token or lifetime <= 0:
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                raise TMEError("TME returned an invalid authentication response") from None
            self._token = token
            self._expires = time.monotonic() + max(0.0, lifetime - min(30.0, lifetime / 10))
            return token

    async def get(
        self, path: str, params: list[tuple[str, Any]], *, anonymous: bool = False
    ) -> dict[str, Any]:
        token = await self._access_token()
        headers = {"Accept-Language": self.settings.language}
        if anonymous:
            headers["request-context"] = "anonymous"
        for attempt in range(3):
            headers["Authorization"] = f"Bearer {token}"
            await self._pace(path)
            try:
                response = await self.http.get(path, params=params, headers=headers)
            except httpx.RequestError as exc:
                if attempt < 2:
                    await asyncio.sleep(0.25 * (2**attempt))
                    continue
                raise TMEError(f"TME connection failed ({type(exc).__name__})") from None
            if response.status_code == 401 and attempt == 0:
                token = await self._access_token(force=True)
                continue
            if response.status_code in (429, 502, 503, 504) and attempt < 2:
                await asyncio.sleep(0.5 * (2**attempt))
                continue
            if not response.is_success:
                raise self._error(response)
            try:
                payload = json.loads(response.content, parse_float=Decimal)
            except (ValueError, UnicodeDecodeError):
                raise TMEError("TME returned invalid JSON") from None
            if not isinstance(payload, dict) or payload.get("status") != "OK" or not isinstance(payload.get("data"), dict):
                raise TMEError("TME returned an unexpected response structure or failure status")
            return payload["data"]
        raise TMEError("TME request failed after retries")
