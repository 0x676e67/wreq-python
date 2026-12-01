import pytest

from wreq import iter_lines
from wreq.header import HeaderMap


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
    frames = [memoryview(b"one\r"), memoryview(b"\ntwo\nthree"), HeaderMap()]
    assert [line async for line in iter_lines(FakeResponse(frames))] == [
        b"one", b"two", b"three"
    ]
