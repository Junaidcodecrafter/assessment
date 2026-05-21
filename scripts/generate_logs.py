#!/usr/bin/env python3
"""
generate_logs.py — Generate representative server log files for testing.

Produces log files matching the shape described in the assessment:
- Standard lines (90-95%)
- Variant timestamp formats (~3%)
- Different response time units (~2%)
- Missing/dash status codes (~1%)
- Extra fields (user agents, referrers) (~2%)
- JSON-formatted lines (~1%)
- Malformed lines (blank, partial, stack traces) (~1%)

Usage:
    python scripts/generate_logs.py                         # 10,000 lines to sample.log
    python scripts/generate_logs.py --lines 50000           # Custom line count
    python scripts/generate_logs.py --output test.log       # Custom output path
    python scripts/generate_logs.py --seed 42               # Reproducible output
"""

import argparse
import random
import json
import sys
from datetime import datetime, timedelta, timezone


# ── Realistic data pools ─────────────────────────────────────────────────────

ENDPOINTS = [
    ("GET", "/api/users"),
    ("GET", "/api/users/{id}"),
    ("POST", "/api/users"),
    ("PUT", "/api/users/{id}"),
    ("DELETE", "/api/users/{id}"),
    ("GET", "/api/products"),
    ("GET", "/api/products/{id}"),
    ("POST", "/api/products"),
    ("GET", "/api/orders"),
    ("POST", "/api/orders"),
    ("GET", "/api/orders/{id}"),
    ("POST", "/api/login"),
    ("POST", "/api/logout"),
    ("POST", "/api/register"),
    ("GET", "/api/health"),
    ("GET", "/api/metrics"),
    ("GET", "/api/search"),
    ("GET", "/"),
    ("GET", "/static/js/app.js"),
    ("GET", "/static/css/style.css"),
    ("GET", "/favicon.ico"),
    ("GET", "/api/dashboard"),
    ("PATCH", "/api/users/{id}/settings"),
    ("GET", "/api/notifications"),
    ("POST", "/api/upload"),
]

IPS = [
    "192.168.1.42", "192.168.1.100", "192.168.1.155",
    "10.0.0.7", "10.0.0.12", "10.0.0.33", "10.0.0.88",
    "172.16.0.5", "172.16.0.22", "172.16.0.101",
    "203.0.113.50", "203.0.113.195",
    "198.51.100.14", "198.51.100.72",
    "8.8.8.8", "1.1.1.1",
]

USER_AGENTS = [
    '"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"',
    '"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15"',
    '"Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36"',
    '"curl/8.4.0"',
    '"python-requests/2.31.0"',
    '"PostmanRuntime/7.36.0"',
]

REFERRERS = [
    '"https://example.com/dashboard"',
    '"https://google.com/search?q=api"',
    '"https://internal.app/admin"',
    '"-"',
]

STACK_TRACES = [
    "java.lang.NullPointerException: Cannot invoke method on null",
    "\tat com.example.api.UserController.getUser(UserController.java:42)",
    "\tat com.example.api.Router.handle(Router.java:128)",
    "Traceback (most recent call last):",
    '  File "/app/server.py", line 89, in handle_request',
    "    return process(data)",
    "TypeError: 'NoneType' object is not subscriptable",
    "Caused by: java.sql.SQLException: Connection timed out",
    "    ... 15 more",
    "WARN: connection pool exhausted, waiting for available connection",
]


def generate_timestamp_iso(dt: datetime) -> str:
    """Standard ISO 8601 timestamp."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def generate_timestamp_slash(dt: datetime) -> str:
    """Slash-separated: 2024/03/15 14:23:01"""
    return dt.strftime("%Y/%m/%d %H:%M:%S")


def generate_timestamp_human(dt: datetime) -> str:
    """Human readable: 15-Mar-2024 14:23:01"""
    return dt.strftime("%d-%b-%Y %H:%M:%S")


def generate_timestamp_epoch(dt: datetime) -> str:
    """Unix epoch: 1710512581"""
    return str(int(dt.timestamp()))


def generate_response_time_ms(base_ms: float) -> str:
    """Standard: 142ms"""
    return f"{int(base_ms)}ms"


def generate_response_time_seconds(base_ms: float) -> str:
    """Seconds: 0.142s"""
    return f"{base_ms / 1000:.3f}s"


def generate_response_time_bare(base_ms: float) -> str:
    """Bare number: 142"""
    return str(int(base_ms))


def random_status(rng: random.Random) -> int:
    """Weighted random status code."""
    roll = rng.random()
    if roll < 0.70:
        return 200
    elif roll < 0.78:
        return 201
    elif roll < 0.82:
        return 204
    elif roll < 0.85:
        return 301
    elif roll < 0.87:
        return 304
    elif roll < 0.91:
        return 400
    elif roll < 0.94:
        return 401
    elif roll < 0.96:
        return 403
    elif roll < 0.98:
        return 404
    elif roll < 0.99:
        return 500
    else:
        return rng.choice([502, 503, 429])


def random_response_time(rng: random.Random, method: str, status: int) -> float:
    """Generate a realistic response time in ms."""
    base = rng.gauss(120, 60)
    if method == "POST":
        base *= 1.5
    if method in ("PUT", "PATCH"):
        base *= 1.3
    if status >= 500:
        base *= 3  # Server errors are often slow
    if rng.random() < 0.02:
        base *= rng.uniform(5, 20)  # Occasional outliers
    return max(1, base)


def generate_standard_line(rng: random.Random, dt: datetime) -> str:
    """Generate a standard log line."""
    method, path = rng.choice(ENDPOINTS)
    if "{id}" in path:
        path = path.replace("{id}", str(rng.randint(1, 999)))
    if path == "/api/search":
        path += f"?q={''.join(rng.choices('abcdefgh', k=rng.randint(3, 8)))}"

    ip = rng.choice(IPS)
    status = random_status(rng)
    rt = random_response_time(rng, method, status)
    ts = generate_timestamp_iso(dt)

    return f"{ts} {ip} {method} {path} {status} {int(rt)}ms"


def generate_variant_timestamp_line(rng: random.Random, dt: datetime) -> str:
    """Generate a line with a non-ISO timestamp format."""
    method, path = rng.choice(ENDPOINTS)
    if "{id}" in path:
        path = path.replace("{id}", str(rng.randint(1, 999)))

    ip = rng.choice(IPS)
    status = random_status(rng)
    rt = random_response_time(rng, method, status)

    ts_fn = rng.choice([generate_timestamp_slash, generate_timestamp_human, generate_timestamp_epoch])
    ts = ts_fn(dt)

    return f"{ts} {ip} {method} {path} {status} {int(rt)}ms"


def generate_variant_rt_line(rng: random.Random, dt: datetime) -> str:
    """Generate a line with non-standard response time format."""
    method, path = rng.choice(ENDPOINTS)
    if "{id}" in path:
        path = path.replace("{id}", str(rng.randint(1, 999)))

    ip = rng.choice(IPS)
    status = random_status(rng)
    rt = random_response_time(rng, method, status)
    ts = generate_timestamp_iso(dt)

    rt_fn = rng.choice([generate_response_time_seconds, generate_response_time_bare])
    rt_str = rt_fn(rt)

    return f"{ts} {ip} {method} {path} {status} {rt_str}"


def generate_missing_status_line(rng: random.Random, dt: datetime) -> str:
    """Generate a line with a missing or dash status code."""
    method, path = rng.choice(ENDPOINTS)
    if "{id}" in path:
        path = path.replace("{id}", str(rng.randint(1, 999)))

    ip = rng.choice(IPS)
    rt = random_response_time(rng, method, 200)
    ts = generate_timestamp_iso(dt)

    return f"{ts} {ip} {method} {path} - {int(rt)}ms"


def generate_extra_fields_line(rng: random.Random, dt: datetime) -> str:
    """Generate a line with extra fields appended (user agent, referrer)."""
    method, path = rng.choice(ENDPOINTS)
    if "{id}" in path:
        path = path.replace("{id}", str(rng.randint(1, 999)))

    ip = rng.choice(IPS)
    status = random_status(rng)
    rt = random_response_time(rng, method, status)
    ts = generate_timestamp_iso(dt)
    ua = rng.choice(USER_AGENTS)
    ref = rng.choice(REFERRERS)

    return f"{ts} {ip} {method} {path} {status} {int(rt)}ms {ua} {ref}"


def generate_json_line(rng: random.Random, dt: datetime) -> str:
    """Generate a JSON-formatted log line."""
    method, path = rng.choice(ENDPOINTS)
    if "{id}" in path:
        path = path.replace("{id}", str(rng.randint(1, 999)))

    ip = rng.choice(IPS)
    status = random_status(rng)
    rt = random_response_time(rng, method, status)

    data = {
        "timestamp": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ip": ip,
        "method": method,
        "path": path,
        "status": status,
        "response_time_ms": round(rt, 2),
        "level": "INFO" if status < 400 else "ERROR",
    }
    return json.dumps(data)


def generate_malformed_line(rng: random.Random) -> str:
    """Generate a malformed line."""
    roll = rng.random()
    if roll < 0.15:
        return ""  # Blank line
    elif roll < 0.35:
        return rng.choice(STACK_TRACES)
    elif roll < 0.50:
        # Partial write — truncated mid-line
        dt = datetime(2024, 3, rng.randint(1, 30), rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59))
        return f"{generate_timestamp_iso(dt)} {rng.choice(IPS)} GE"
    elif roll < 0.65:
        # Binary garbage
        return "\\x00\\x1f\\x8b\\x08 CORRUPT ENTRY"
    elif roll < 0.80:
        # Missing everything
        return "--- no data ---"
    else:
        # Random text
        return rng.choice([
            "Server restarting...",
            "=== Application startup at {}  ===".format(
                datetime(2024, 3, rng.randint(1, 30)).isoformat()
            ),
            "DEBUG: connection pool size = 25",
            "NOTE: Log format changed by ops team on 2024-03-20",
        ])


def main():
    parser = argparse.ArgumentParser(
        description="Generate representative server log files for testing the log analyzer."
    )
    parser.add_argument("--lines", type=int, default=10000, help="Number of lines to generate (default: 10000)")
    parser.add_argument("--output", "-o", default="sample.log", help="Output file path (default: sample.log)")
    parser.add_argument("--seed", type=int, default=None, help="Random seed for reproducibility")
    args = parser.parse_args()

    rng = random.Random(args.seed)

    # Start time: a few hours in the past
    start_time = datetime(2024, 3, 15, 10, 0, 0, tzinfo=timezone.utc)

    lines = []
    current_time = start_time

    for i in range(args.lines):
        # Advance time by 0-3 seconds
        current_time += timedelta(seconds=rng.uniform(0.1, 3.0))

        # Decide line type with weighted probabilities
        roll = rng.random()

        if roll < 0.88:
            # Standard line (~88%)
            line = generate_standard_line(rng, current_time)
        elif roll < 0.91:
            # Variant timestamp (~3%)
            line = generate_variant_timestamp_line(rng, current_time)
        elif roll < 0.93:
            # Variant response time (~2%)
            line = generate_variant_rt_line(rng, current_time)
        elif roll < 0.94:
            # Missing status (~1%)
            line = generate_missing_status_line(rng, current_time)
        elif roll < 0.96:
            # Extra fields (~2%)
            line = generate_extra_fields_line(rng, current_time)
        elif roll < 0.975:
            # JSON line (~1.5%)
            line = generate_json_line(rng, current_time)
        else:
            # Malformed (~2.5%)
            line = generate_malformed_line(rng)

        lines.append(line)

    # Write output
    with open(args.output, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    total = args.lines
    print(f"[OK] Generated {total:,} lines -> {args.output}")
    print(f"     File size: {len(chr(10).join(lines)) / 1024:.1f} KB")


if __name__ == "__main__":
    main()
