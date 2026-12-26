import asyncio
from datetime import timedelta

import pytest
import wreq

from cancellation_test import local_server
from wreq.exceptions import (
    BodyTimeoutError,
    ConnectTimeoutError,
    ResponseTimeoutError,
    TimeoutError,
)


def test_timeout_subclasses_are_public():
    assert issubclass(ConnectTimeoutError, TimeoutError)
    assert issubclass(ResponseTimeoutError, TimeoutError)
    assert issubclass(BodyTimeoutError, TimeoutError)


@pytest.mark.asyncio
async def test_read_body_timeout_is_timeout_error():
    async with local_server() as (url, connections), wreq.Client(
        proxies=[], read_timeout=timedelta(milliseconds=30)
    ) as client:
        task = asyncio.create_task(client.get(url))
        _, writer = await asyncio.wait_for(connections.get(), 5)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\n\r\n")
        await writer.drain()
        async with await task as response:
            with pytest.raises(BodyTimeoutError) as caught:
                await response.bytes()
            assert isinstance(caught.value, TimeoutError)


@pytest.mark.asyncio
async def test_waiting_for_headers_is_timeout_error():
    async with local_server() as (url, connections), wreq.Client(
        proxies=[], read_timeout=timedelta(milliseconds=30)
    ) as client:
        task = asyncio.create_task(client.get(url))
        await asyncio.wait_for(connections.get(), 5)
        with pytest.raises(ResponseTimeoutError) as caught:
            await task
        assert isinstance(caught.value, TimeoutError)
