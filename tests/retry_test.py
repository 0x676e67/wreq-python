from types import SimpleNamespace

import pytest

from wreq import Method, request_with_retries
from wreq.header import HeaderMap
from wreq.exceptions import ConnectionError
from cancellation_test import local_server


class FakeResponse:
    def __init__(self, status, headers=None):
        self.status = SimpleNamespace(as_int=lambda: status)
        self.headers = HeaderMap(headers or {})
        self.closed = False

    async def close(self):
        self.closed = True


class FakeClient:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = 0

    async def request(self, method, url, **kwargs):
        self.calls += 1
        return next(self.responses)


@pytest.mark.asyncio
async def test_retries_status_and_calls_hooks():
    first = FakeResponse(503, {"Retry-After": "0"})
    second = FakeResponse(200)
    client = FakeClient([first, second])
    events = []

    async def on_request(method, url, attempt):
        events.append(("request", attempt))

    def on_response(response, attempt):
        events.append(("response", attempt))

    result = await request_with_retries(
        client, Method.GET, "https://example.test", on_request=on_request,
        on_response=on_response,
    )
    assert result is second
    assert first.closed and not second.closed
    assert events == [
        ("request", 1), ("response", 1), ("request", 2), ("response", 2)
    ]


@pytest.mark.asyncio
async def test_post_is_not_retried():
    client = FakeClient([FakeResponse(503)])
    result = await request_with_retries(client, Method.POST, "https://example.test")
    assert result.status.as_int() == 503
    assert client.calls == 1


@pytest.mark.asyncio
async def test_request_body_is_not_replayed():
    client = FakeClient([FakeResponse(503)])
    await request_with_retries(
        client, Method.GET, "https://example.test", body=b"payload"
    )
    assert client.calls == 1


@pytest.mark.asyncio
async def test_hook_failure_closes_response():
    response = FakeResponse(200)

    def fail(response, attempt):
        raise RuntimeError("hook failed")

    with pytest.raises(RuntimeError, match="hook failed"):
        await request_with_retries(
            FakeClient([response]), Method.GET, "https://example.test", on_response=fail
        )
    assert response.closed


@pytest.mark.asyncio
async def test_retries_real_http_response():
    import asyncio
    import wreq

    async with local_server() as (url, connections), wreq.Client(proxies=[]) as client:
        task = asyncio.create_task(
            request_with_retries(client, Method.GET, url, max_delay=0)
        )
        for status in (503, 200):
            _, writer = await asyncio.wait_for(connections.get(), 5)
            writer.write(
                f"HTTP/1.1 {status} Test\r\nContent-Length: 0\r\n\r\n".encode()
            )
            await writer.drain()
        async with await asyncio.wait_for(task, 5) as response:
            assert response.status.as_int() == 200


@pytest.mark.asyncio
async def test_connection_failure_retries_only_safe_methods():
    class FailingClient:
        def __init__(self):
            self.calls = 0

        async def request(self, method, url, **kwargs):
            self.calls += 1
            raise ConnectionError("offline")

    client = FailingClient()
    with pytest.raises(ConnectionError):
        await request_with_retries(
            client, Method.GET, "https://example.test", max_attempts=2, max_delay=0
        )
    assert client.calls == 2

    client = FailingClient()
    with pytest.raises(ConnectionError):
        await request_with_retries(
            client, Method.POST, "https://example.test", max_attempts=2, max_delay=0
        )
    assert client.calls == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [429, 503])
async def test_retry_after_above_budget_returns_open_response(status):
    response = FakeResponse(status, {"Retry-After": "120"})
    client = FakeClient([response])
    assert await request_with_retries(client, Method.GET, "http://example.test", max_delay=30) is response
    assert client.calls == 1 and not response.closed
