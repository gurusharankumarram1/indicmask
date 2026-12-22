"""Wall-clock latency and CLI throughput on generated inputs."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from synthetic_logs import log_lines

from indicmask import Analyzer, Masker, PrivacyProxy

TYPICAL_1KB = (
    "Namaste team, customer Ramesh ne call kiya tha regarding order #4500123987. Unka mobile "
    "+91 98765 43210 hai aur email demo.contact@example.com. Aadhaar verification ke liye "
    "2345 6789 0124 diya hai, PAN ABCPE1234F. Payment UPI se ramesh.k@okaxis par hua, amount "
    "Rs. 2,499.00 on 24/11/2026. Delivery address: Flat 12, MG Road, Bengaluru, pincode 560001. "
    "Please check the refund status, ticket INC-20261124-0042 is still open. Agent note: "
    "customer was polite, asked for callback after 5 pm. Previous complaint about late delivery "
    "resolved. Next steps: verify KYC documents, update CRM, send confirmation SMS. Bhai jaldi "
    "karo, customer bahut baar follow up kar chuka hai. Card 4111 1111 1111 1111 was declined "
    "earlier, so we switched to UPI. Shipment AWB 1234567890 via courier, expected by Friday. "
    "Gaadi number MH 12 AB 1234 se pickup hoga. Refund IFSC SBIN0001234, alternate mail "
    "client+news@mail.example.org. Thanks and regards, customer support desk, Pune."
)
CLEAN_1KB = (
    "Namaste team, aaj ki meeting ka summary: release 2.4 ka QA complete ho gaya hai aur "
    "staging pe deploy kar diya. Performance tests me p95 latency 120 ms se 95 ms ho gayi. "
    "Three open bugs hain: login page ka alignment, dark mode me icons, aur export button. "
    "Design team ne naye mockups share kiye, feedback Friday tak dena hai. Marketing wants a "
    "blog post about the new dashboard; draft is in the shared folder. Budget review next week, "
    "please update your estimates. Kal standup 10:30 baje hoga instead of 10. Office me "
    "annual celebration Thursday ko hai, sab log aana. Reminder: timesheets submit karo by "
    "end of day. The vendor call moved to Monday afternoon. Overall sprint velocity was good, "
    "we closed 34 of 40 points. Retro notes: better ticket descriptions, fewer meetings, more "
    "pairing. Thanks everyone for the hard work this sprint, chalo next sprint bhi aise hi! "
    "Agle hafte ka plan: onboarding docs update, 3 new hires ka setup, and a demo for sales."
)


def percentile(samples: list[float], pct: float) -> float:
    if not samples:
        raise ValueError("percentile of empty sample list")
    ordered = sorted(samples)
    rank = (len(ordered) - 1) * pct / 100
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def measure(fn: Callable[[], object], iterations: int, warmup: int) -> dict[str, float]:
    for _ in range(warmup):
        fn()
    samples = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        fn()
        samples.append((time.perf_counter_ns() - start) / 1e6)
    return {"p50_ms": percentile(samples, 50), "p95_ms": percentile(samples, 95)}


def python_times(iterations: int, warmup: int) -> dict[str, dict[str, float]]:
    analyzer = Analyzer()
    proxy = PrivacyProxy(Masker(analyzer))
    prompt = TYPICAL_1KB + " " + CLEAN_1KB
    return {
        "typical": measure(lambda: analyzer.analyze(TYPICAL_1KB), iterations, warmup),
        "clean": measure(lambda: analyzer.analyze(CLEAN_1KB), iterations, warmup),
        "proxy": measure(lambda: proxy.ask(prompt, lambda text, _: text), iterations, warmup),
    }


def node_times(iterations: int, warmup: int) -> dict[str, dict[str, float]]:
    runner = Path(__file__).with_name("ts_perf.mjs")
    result = subprocess.run(
        ["node", str(runner), str(iterations), str(warmup)],
        input=json.dumps({"typical": TYPICAL_1KB, "clean": CLEAN_1KB}),
        capture_output=True,
        text=True,
        check=True,
    )
    data: dict[str, dict[str, float]] = json.loads(result.stdout)
    return data


def log_bytes(size: int) -> bytes:
    data = bytearray()
    for line in log_lines():
        data.extend(line.encode())
        if len(data) >= size:
            break
    return bytes(data)


def cli_times(size: int) -> dict[str, float]:
    data = log_bytes(size)
    result = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("cli.py"))],
        input=data,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        check=True,
    )
    seconds, peak = json.loads(result.stderr.splitlines()[-1])
    return {"bytes": len(data), "mib_s": len(data) / (1024 * 1024 * seconds), "peak_mib": peak}
