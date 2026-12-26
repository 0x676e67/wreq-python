"""Line-oriented reading for streamed response bodies."""

from collections.abc import AsyncIterator

from .wreq import Response


async def iter_lines(response: Response) -> AsyncIterator[bytes]:
    """Yield body lines without newlines, even when lines span network frames.

    HTTP trailers are skipped. The response body is consumed by this iterator.
    """
    pending = bytearray()
    async with response.stream() as stream:
        async for frame in stream:
            if not isinstance(frame, memoryview):
                continue
            pending.extend(frame)
            while (end := pending.find(b"\n")) != -1:
                line = bytes(pending[:end])
                del pending[: end + 1]
                yield line.removesuffix(b"\r")
    if pending:
        yield bytes(pending)
