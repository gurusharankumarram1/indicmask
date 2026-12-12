"""Every recognizer and the normalizer stay fast on adversarial 100 KB inputs."""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest
from helpers import grows_linearly

from indicmask.normalize import PROFILES, normalize
from indicmask.recognizers import CompiledRecognizer, builtin_recognizers

SIZE = 100_000
LIMIT_SECONDS = 0.050

ADVERSARIAL = {
    "digits": "9" * SIZE,
    "spaced_digits": "9 " * (SIZE // 2),
    "hyphen_digits": "98-" * (SIZE // 3),
    "dotted_digits": "1." * (SIZE // 2),
    "double_separators": "9--" * (SIZE // 3),
    "upper": "A" * SIZE,
    "upper_digits": "AB1" * (SIZE // 3),
    "pan_prefix": "ABCPE1234" * (SIZE // 9),
    "at_signs": "a@" * (SIZE // 2),
    "local_parts": "a." * (SIZE // 2) + "@",
    "no_tld": "a@b." * (SIZE // 4),
    "glyphs": "9O" * (SIZE // 2),
    "zero_width": "9\u200b" * (SIZE // 2),
    "months": "12 May " * (SIZE // 7),
    "plus_prefix": "+91 " * (SIZE // 4),
}


def _best_time(fn: Callable[[], object], limit: float = LIMIT_SECONDS) -> float:
    """Fastest of up to ten runs, stopping once one is under `limit`.

    Other programs on the machine can slow single runs down; a pattern that
    really backtracks is slow on every run and still fails.
    """
    best = float("inf")
    for _ in range(10):
        start = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - start)
        if best < limit:
            break
    return best


@pytest.mark.parametrize("recognizer", builtin_recognizers(), ids=lambda r: r.spec.id)
@pytest.mark.parametrize("name", sorted(ADVERSARIAL))
def test_recognizer_is_fast_on_adversarial_input(recognizer: CompiledRecognizer, name: str) -> None:
    text = ADVERSARIAL[name]
    elapsed = _best_time(lambda: list(recognizer.find(text)))
    assert elapsed < LIMIT_SECONDS, f"{recognizer.spec.id} on {name}: {elapsed * 1000:.1f} ms"


def _interleaved_best(
    small: Callable[[], object], large: Callable[[], object]
) -> tuple[float, float]:
    best_small = best_large = float("inf")
    for _ in range(5):
        for fn, is_small in ((small, True), (large, False)):
            start = time.perf_counter()
            fn()
            elapsed = time.perf_counter() - start
            if is_small:
                best_small = min(best_small, elapsed)
            else:
                best_large = min(best_large, elapsed)
    return best_small, best_large


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("name", sorted(ADVERSARIAL))
def test_normalize_scales_linearly_on_adversarial_input(profile: str, name: str) -> None:
    # Normalization does real work for every character it removes or maps, so
    # it is held to linear growth rather than to the per-recognizer limit:
    # four times the input may cost at most eight times as long (quadratic
    # behaviour would cost sixteen times as long).
    text = ADVERSARIAL[name]
    for _ in range(3):
        quarter, full = _interleaved_best(
            lambda: normalize(text[: SIZE // 4], profile),  # type: ignore[arg-type]
            lambda: normalize(text, profile),  # type: ignore[arg-type]
        )
        if full < 0.5 and full < 8 * quarter + 0.005:
            break
    assert full < 0.5, f"{profile} on {name}: {full * 1000:.1f} ms"
    assert full < 8 * quarter + 0.005, f"{profile} on {name}: {quarter=:.4f} {full=:.4f}"


def _quadratic(text: str) -> int:
    n = len(text) // 8
    return sum(1 for _ in range(n) for _ in range(n))


def test_growth_check_rejects_quadratic_work() -> None:
    assert not grows_linearly(_quadratic, "abcd", 500, 2_000)
