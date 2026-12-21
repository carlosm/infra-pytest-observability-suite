"""Deterministic polling utility with injectable clock and sleep functions."""

from __future__ import annotations

import time
from collections.abc import Callable


def eventually[T](
    fn: Callable[[], T | None],
    *,
    timeout: float = 15.0,
    interval: float = 0.25,
    time_scale: float = 1.0,
    description: str = "condition",
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Poll `fn` until it returns a non-None truthy value, or raise TimeoutError."""
    scaled_timeout = max(0.05, timeout * time_scale)
    deadline = clock() + scaled_timeout
    last_exc: Exception | None = None

    while True:
        try:
            result = fn()
            if result is not None and result is not False:
                return result
        except Exception as exc:
            last_exc = exc

        now = clock()
        if now >= deadline:
            break
        remaining = deadline - now
        sleep(min(interval, max(0.0, remaining)))

    msg = f"Timed out after {scaled_timeout:.2f}s waiting for {description}"
    if last_exc is not None:
        msg += f" (last error: {type(last_exc).__name__}: {last_exc})"
    raise TimeoutError(msg)
