import pytest
import asyncio
import wreq

from wreq import iter_lines
from cancellation_test import local_server


class FakeStream:
    def __init__(self, frames):
        self.frames = frames

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def __aiter__(self):
        for frame in self.frames:
            yield frame


class FakeResponse:
    def __init__(self, frames):
        self.frames = frames

    def stream(self):
        return FakeStream(self.frames)


@pytest.mark.asyncio
async def test_iter_lines_across_frames_and_trailers():
    frames = [memoryview(b"one\r"), memoryview(b"\ntwo\nthree"), object()]
    assert [line async for line in iter_lines(FakeResponse(frames))] == [
        b"one", b"two", b"three"
    ]


@pytest.mark.asyncio
async def test_iter_lines_from_real_response():
    async with local_server() as (url, connections), wreq.Client(proxies=[]) as client:
        task = asyncio.create_task(client.get(url))
        _, writer = await asyncio.wait_for(connections.get(), 5)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 14\r\n\r\none\r")
        await writer.drain()
        response = await task
        writer.write(b"\ntwo\nthree")
        await writer.drain()
        async with response:
            assert [line async for line in iter_lines(response)] == [
                b"one", b"two", b"three"
            ]
