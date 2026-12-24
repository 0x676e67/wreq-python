import asyncio

import pytest
import wreq


@pytest.mark.asyncio
async def test_redirect_and_connection_reuse():
    connections = 0
    requests = []
    writers = []

    async def serve(reader, writer):
        nonlocal connections
        connections += 1
        writers.append(writer)
        try:
            while True:
                try:
                    head = await reader.readuntil(b"\r\n\r\n")
                except (asyncio.IncompleteReadError, ConnectionResetError):
                    break
                path = head.split(b" ", 2)[1]
                requests.append(path)
                if path == b"/redirect":
                    writer.write(
                        b"HTTP/1.1 302 Found\r\nLocation: /ok\r\n"
                        b"Content-Length: 0\r\n\r\n"
                    )
                else:
                    writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
    try:
        async with wreq.Client(proxies=[], redirect=wreq.Policy.limited()) as client:
            async with await asyncio.wait_for(client.get(url + "/redirect"), 3) as response:
                assert await response.text() == "ok"
            async with await asyncio.wait_for(client.get(url + "/ok"), 3) as response:
                assert await response.text() == "ok"
        assert requests == [b"/redirect", b"/ok", b"/ok"]
        assert connections == 1
    finally:
        server.close()
        for writer in writers:
            writer.close()
        await asyncio.gather(*(writer.wait_closed() for writer in writers))
        await server.wait_closed()


@pytest.mark.asyncio
async def test_http_proxy_receives_absolute_uri():
    seen = []

    async def proxy(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        seen.append(head.split(b"\r\n", 1)[0])
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(proxy, "127.0.0.1", 0)
    proxy_url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
    try:
        async with wreq.Client(proxies=[wreq.Proxy.http(proxy_url)]) as client:
            async with await asyncio.wait_for(
                client.get("http://example.invalid/path"), 3
            ) as response:
                assert await response.text() == "ok"
        assert seen == [b"GET http://example.invalid/path HTTP/1.1"]
    finally:
        server.close()
        await server.wait_closed()
