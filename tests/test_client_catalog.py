import asyncio
import json
from urllib.parse import parse_qs

import httpx
import pytest

from tme_mcp.catalog import Catalog, ParameterFilter
from tme_mcp.client import TMEClient, TMEError
from tme_mcp.config import Settings


def run(coro):
    return asyncio.run(coro)


def make_client(handler):
    http = httpx.AsyncClient(base_url="https://api.tme.eu", transport=httpx.MockTransport(handler))
    return TMEClient(Settings("token", "secret", "RO", "EUR"), http)


def response(data):
    return httpx.Response(200, json={"status": "OK", "data": data})


def test_oauth_cache_and_search_facet_encoding():
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.path == "/auth/token":
            assert request.method == "POST"
            assert request.headers["authorization"].startswith("Basic ")
            assert request.content == b"grant_type=client_credentials"
            return httpx.Response(200, json={"access_token": "access", "expires_in": 300})
        assert request.headers["authorization"] == "Bearer access"
        assert request.headers["request-context"] == "anonymous"
        query = parse_qs(request.url.query.decode())
        assert query["parameters[0][id]"] == ["2"]
        assert query["parameters[0][values][]"] == ["156", "179"]
        assert query["page"] == ["2"]
        assert query["country"] == ["RO"]
        assert query["filter[in_stock]"] == ["true"]
        return response({"products": {"elements": []}, "parameters": {"elements": []}, "counters": {"page": 2}})

    async def check():
        client = make_client(handler)
        try:
            catalog = Catalog(client)
            for _ in range(2):
                result = await catalog.search("LM358", None, None, [ParameterFilter(id=2, values=[156, 179])], 2, 20, True, in_stock=True)
                assert result["match_type"] == "broad_tme_search"
                assert result["counters"]["page"] == 2
        finally:
            await client.http.aclose()
    run(check())
    assert sum(r.url.path == "/auth/token" for r in calls) == 1


def test_refresh_on_unauthorized_and_safe_errors():
    auth_count = 0
    reads = 0

    def handler(request):
        nonlocal auth_count, reads
        if request.url.path == "/auth/token":
            auth_count += 1
            return httpx.Response(200, json={"access_token": f"token{auth_count}", "expires_in": 300})
        reads += 1
        if reads == 1:
            return httpx.Response(401)
        if reads == 2:
            assert request.headers["authorization"] == "Bearer token2"
            return response({"elements": []})
        return httpx.Response(400, json={"code": "E_INPUT_PARAMS_VALIDATION_ERROR", "message": "secret"})

    async def check():
        client = make_client(handler)
        try:
            assert await client.get("/products", []) == {"elements": []}
            with pytest.raises(TMEError, match="E_INPUT_PARAMS_VALIDATION_ERROR") as exc:
                await client.get("/products", [])
            assert "secret" not in str(exc.value)
        finally:
            await client.http.aclose()
    run(check())
    assert auth_count == 2


def test_symbol_batch_limit_missing_and_precision():
    batches = []

    def handler(request):
        if request.url.path == "/auth/token":
            return httpx.Response(200, json={"access_token": "access", "expires_in": 300})
        query = parse_qs(request.url.query.decode())
        batch = query["symbols[]"]
        batches.append(batch)
        results = [{"symbol": symbol, "stock_quantity": 1, "prices": {"elements": [{"amount": 1, "price": 0.1}]}} for symbol in batch if symbol != "S50"]
        return response({"elements": results})

    async def check():
        client = make_client(handler)
        try:
            result = await Catalog(client).prices([f"S{i}" for i in range(51)], False)
            assert result["missing_symbols"] == ["S50"]
            assert str(result["items"][0]["prices"]["elements"][0]["price"]) == "0.1"
        finally:
            await client.http.aclose()
    run(check())
    assert [len(batch) for batch in batches] == [50, 1]


def test_exact_mpn_rejects_nonmatching_results_and_suggestions_are_distinct():
    def handler(request):
        if request.url.path == "/auth/token":
            return httpx.Response(200, json={"access_token": "access", "expires_in": 300})
        if request.url.path == "/products":
            return response({"elements": [
                {"symbol": "A", "manufacturer_symbols": ["LM358"]},
                {"symbol": "B", "manufacturer_symbols": ["LM358B"]},
            ]})
        return response({"elements": ["C"]})

    async def check():
        client = make_client(handler)
        try:
            c = Catalog(client)
            result = await c.lookup(["LM358", "UNKNOWN"], "manufacturer_part_number", False)
            assert [p["symbol"] for p in result["matches"][0]["products"]] == ["A"]
            assert result["matches"][1]["products"] == []
            similar = await c.suggestions("A", "similar", False)
            related = await c.suggestions("A", "related", False)
            assert "unverified" in similar["notice"]
            assert "accessories" in related["notice"]
        finally:
            await client.http.aclose()
    run(check())


def test_bad_configuration_does_not_expose_secrets(monkeypatch):
    monkeypatch.setenv("TME_APP_TOKEN", "some-secret-token")
    monkeypatch.setenv("TME_APP_SECRET", "some-secret")
    monkeypatch.setenv("TME_APP_COUNTRY", "invalid")
    monkeypatch.setenv("TME_APP_CURRENCY", "EUR")
    with pytest.raises(ValueError) as exc:
        Settings.from_env()
    assert "secret" not in str(exc.value)


def test_expired_token_is_replaced_and_validation_details_are_redacted():
    auth_count = 0

    def handler(request):
        nonlocal auth_count
        if request.url.path == "/auth/token":
            auth_count += 1
            return httpx.Response(200, json={"access_token": f"access{auth_count}", "expires_in": 300})
        if auth_count == 1:
            return response({"elements": []})
        return httpx.Response(400, json={
            "code": "E_INPUT_PARAMS_VALIDATION_ERROR",
            "error_data": [{"field": "symbols[0]", "message": "invalid secret"}],
        })

    async def check():
        client = make_client(handler)
        try:
            await client.get("/products", [])
            client._expires = 0
            with pytest.raises(TMEError) as exc:
                await client.get("/products", [])
            assert "symbols[0]" in str(exc.value)
            assert "[redacted]" in str(exc.value)
            assert "secret" not in str(exc.value)
        finally:
            await client.http.aclose()
    run(check())
    assert auth_count == 2
