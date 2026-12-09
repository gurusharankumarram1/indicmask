"""Seeded synthetic application logs for the parity cases.

The log mixes the line kinds of a typical web service: requests with status
and latency, background jobs, structured events with ids and counts, plain
messages, and a few lines that hold personal data (mobile numbers, email
addresses, PAN, Aadhaar and UPI IDs, card numbers). Every value is synthetic.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterator

PERSONAL_SHARE = 0.03
_PATHS = ("/api/v1/orders", "/api/v1/users/me", "/health", "/api/v2/cart", "/static/app.js")
_EVENTS = ("cache refreshed", "order shipped", "payment captured", "retry scheduled",
           "session expired", "report exported")  # fmt: skip
_WORDS = ("the", "queue", "worker", "finished", "batch", "with", "warnings", "after",
          "timeout", "config", "reloaded", "for", "tenant", "region", "west")  # fmt: skip
_PERSONAL = (
    "user_mobile=+91 98765 43210",
    "contact=ravi.kumar@example.com",
    "pan=ABCPE1234F",
    "aadhaar=2345 6789 0124",
    "upi=ravi.k@okaxis",
    "card=4111 1111 1111 1111",
    "customer called from 9123456780",
)


def _stamp(rng: random.Random, n: int) -> str:
    clock = f"{n // 3600 % 24:02d}:{n // 60 % 60:02d}:{n % 60:02d}"
    return f"2026-11-27T{clock}.{rng.randrange(1000):03d}Z"


def _request(rng: random.Random) -> str:
    return (
        f"INFO http {rng.choice(('GET', 'POST', 'PUT'))} {rng.choice(_PATHS)} "
        f"status={rng.choice((200, 200, 200, 201, 404, 500))} latency_ms={rng.randrange(400)} "
        f"bytes={rng.randrange(100_000)} request_id=req-{rng.randrange(16**8):08x}"
    )


def _job(rng: random.Random) -> str:
    return (
        f"INFO jobs.worker-{rng.randrange(8)} {rng.choice(_EVENTS)} "
        f"job_id={rng.randrange(10**6)} attempts={rng.randrange(1, 4)} took={rng.random():.3f}s"
    )


def _message(rng: random.Random) -> str:
    words = " ".join(rng.choice(_WORDS) for _ in range(rng.randrange(6, 14)))
    return f"{rng.choice(('INFO', 'WARN', 'DEBUG'))} app {words}"


def _personal(rng: random.Random) -> str:
    return f"INFO crm update {rng.choice(_PERSONAL)} source=web"


_KINDS: tuple[tuple[float, Callable[[random.Random], str]], ...] = (
    (0.45, _request),
    (0.27, _job),
    (1.0 - 0.45 - 0.27 - PERSONAL_SHARE, _message),
    (PERSONAL_SHARE, _personal),
)


def log_lines(seed: int = 7) -> Iterator[str]:
    """An endless synthetic log, one line (with its newline) at a time."""
    rng = random.Random(seed)  # noqa: S311  # nosec B311 - reproducible synthetic data
    weights = [weight for weight, _ in _KINDS]
    makers = [maker for _, maker in _KINDS]
    n = 0
    while True:
        maker = rng.choices(makers, weights)[0]
        yield f"{_stamp(rng, n)} {maker(rng)}\n"
        n += 1
