"""Opt-in retries and request lifecycle callbacks for asynchronous requests."""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Callable, Collection
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Any, Unpack

from .exceptions import ConnectionError, TimeoutError
from .wreq import Client, Method, Response

if TYPE_CHECKING:
    from .wreq import Request

_SAFE_METHODS = (Method.GET, Method.HEAD, Method.OPTIONS, Method.TRACE)
_RETRY_STATUSES = frozenset({429, 502, 503, 504})


def _retry_after(response: Response) -> float | None:
    value = response.headers.get("retry-after")
    if value is None:
        return None
    text = bytes(value).decode("ascii", errors="ignore").strip()
    if text.isdecimal():
        return float(text)
    try:
        date = parsedate_to_datetime(text)
        if date.tzinfo is None:
            return None
        return max(0.0, (date - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


async def _call(hook: Callable[..., Any] | None, *args: Any) -> None:
    if hook is not None:
        result = hook(*args)
        if inspect.isawaitable(result):
            await result


async def request_with_retries(
    client: Client,
    method: Method,
    url: str,
    *,
    max_attempts: int = 3,
    retry_statuses: Collection[int] = _RETRY_STATUSES,
    retry_methods: Collection[Method] = _SAFE_METHODS,
    max_delay: float = 30.0,
    on_request: Callable[[Method, str, int], Any] | None = None,
    on_response: Callable[[Response, int], Any] | None = None,
    **kwargs: Unpack[Request],
) -> Response:
    """Send a request with bounded retries and optional lifecycle callbacks.

    The caller owns the returned response. Only safe methods retry by default.
    Set ``raise_for_status=False`` on the client to retry status responses.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    if max_delay < 0:
        raise ValueError("max_delay must not be negative")
    can_retry = method in retry_methods and not any(
        name in kwargs for name in ("body", "multipart", "json", "form")
    )

    for attempt in range(1, max_attempts + 1):
        await _call(on_request, method, url, attempt)
        try:
            response = await client.request(method, url, **kwargs)
        except (ConnectionError, TimeoutError):
            if not can_retry or attempt == max_attempts:
                raise
            delay = min(max_delay, 0.25 * 2 ** min(attempt - 1, 16))
        else:
            try:
                await _call(on_response, response, attempt)
            except BaseException:
                await response.close()
                raise
            if (
                not can_retry
                or attempt == max_attempts
                or response.status.as_int() not in retry_statuses
            ):
                return response
            delay = _retry_after(response)
            if delay is not None and delay > max_delay:
                return response
            await response.close()
            delay = min(
                max_delay,
                delay if delay is not None else 0.25 * 2 ** min(attempt - 1, 16),
            )
        await asyncio.sleep(delay)

    raise AssertionError("unreachable")
