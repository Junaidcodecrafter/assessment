"""
analyzer.py — Statistical analysis engine for parsed log data.

Takes ParseResult from the parser and computes dashboards-worthy metrics:
summary stats, top endpoints, error patterns, traffic over time, etc.
"""

import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Optional


def analyze(parse_result) -> dict:
    """
    Analyze parsed log data and return a comprehensive metrics dictionary.

    Args:
        parse_result: A ParseResult object from log_parser.parse_log_file().

    Returns:
        Dictionary containing all analysis results, ready for JSON serialization.
    """
    entries = parse_result.entries
    valid_count = len(entries)

    if valid_count == 0:
        return _empty_report(parse_result)

    # ── Collect raw data ────────────────────────────────────────────────────

    response_times = [e.response_time_ms for e in entries if e.response_time_ms is not None]
    status_codes = [e.status for e in entries if e.status is not None]
    ips = [e.ip for e in entries if e.ip is not None]
    methods = [e.method for e in entries if e.method is not None]
    paths = [e.path for e in entries if e.path is not None]
    timestamps = [e.timestamp for e in entries if e.timestamp is not None]

    # ── Summary statistics ──────────────────────────────────────────────────

    summary = {
        "total_lines": parse_result.total_lines,
        "parsed_entries": valid_count,
        "malformed_lines": len(parse_result.malformed_lines),
        "blank_lines": parse_result.blank_lines,
        "parse_rate": round(valid_count / max(parse_result.total_lines, 1) * 100, 1),
    }

    # Response time stats
    if response_times:
        sorted_rt = sorted(response_times)
        summary["response_time"] = {
            "avg": round(statistics.mean(response_times), 2),
            "median": round(statistics.median(response_times), 2),
            "p95": round(_percentile(sorted_rt, 95), 2),
            "p99": round(_percentile(sorted_rt, 99), 2),
            "min": round(min(response_times), 2),
            "max": round(max(response_times), 2),
        }
    else:
        summary["response_time"] = None

    # Unique IPs
    summary["unique_ips"] = len(set(ips))

    # Error rate
    errors = [s for s in status_codes if s and s >= 400]
    summary["error_count"] = len(errors)
    summary["error_rate"] = round(len(errors) / max(len(status_codes), 1) * 100, 1)

    # ── Status code distribution ────────────────────────────────────────────

    status_counter = Counter(status_codes)
    status_distribution = {
        "categories": {
            "2xx": sum(v for k, v in status_counter.items() if k and 200 <= k < 300),
            "3xx": sum(v for k, v in status_counter.items() if k and 300 <= k < 400),
            "4xx": sum(v for k, v in status_counter.items() if k and 400 <= k < 500),
            "5xx": sum(v for k, v in status_counter.items() if k and 500 <= k < 600),
        },
        "detailed": dict(status_counter.most_common(20)),
        "missing": sum(1 for e in entries if e.status is None),
    }

    # ── Top endpoints ──────────────────────────────────────────────────────

    endpoint_counter = Counter()
    endpoint_rt = defaultdict(list)
    endpoint_errors = defaultdict(int)

    for entry in entries:
        if entry.path:
            key = f"{entry.method or '?'} {entry.path}"
            endpoint_counter[key] += 1
            if entry.response_time_ms is not None:
                endpoint_rt[key].append(entry.response_time_ms)
            if entry.status and entry.status >= 400:
                endpoint_errors[key] += 1

    # Most popular endpoints
    top_endpoints = [
        {
            "endpoint": ep,
            "count": count,
            "avg_response_time": round(statistics.mean(endpoint_rt[ep]), 2) if endpoint_rt[ep] else None,
            "error_count": endpoint_errors.get(ep, 0),
        }
        for ep, count in endpoint_counter.most_common(15)
    ]

    # Slowest endpoints (by average response time, minimum 3 requests)
    slowest_endpoints = []
    for ep, times in endpoint_rt.items():
        if len(times) >= 2:
            slowest_endpoints.append({
                "endpoint": ep,
                "avg_ms": round(statistics.mean(times), 2),
                "max_ms": round(max(times), 2),
                "p95_ms": round(_percentile(sorted(times), 95), 2),
                "count": endpoint_counter[ep],
            })
    slowest_endpoints.sort(key=lambda x: x["avg_ms"], reverse=True)
    slowest_endpoints = slowest_endpoints[:10]

    # ── Error analysis ──────────────────────────────────────────────────────

    error_entries = [e for e in entries if e.status and e.status >= 400]
    error_by_endpoint = Counter()
    error_by_status = Counter()
    for e in error_entries:
        error_by_endpoint[f"{e.method or '?'} {e.path}"] += 1
        error_by_status[e.status] += 1

    error_analysis = {
        "total_errors": len(error_entries),
        "by_status": dict(error_by_status.most_common(10)),
        "top_error_endpoints": [
            {"endpoint": ep, "count": c}
            for ep, c in error_by_endpoint.most_common(10)
        ],
        "4xx_count": sum(1 for e in error_entries if 400 <= e.status < 500),
        "5xx_count": sum(1 for e in error_entries if 500 <= e.status < 600),
    }

    # ── Traffic over time ───────────────────────────────────────────────────

    traffic_over_time = _compute_traffic_over_time(timestamps)

    # ── Top IPs ─────────────────────────────────────────────────────────────

    ip_counter = Counter(ips)
    top_ips = [
        {"ip": ip, "count": count}
        for ip, count in ip_counter.most_common(10)
    ]

    # ── HTTP method distribution ────────────────────────────────────────────

    method_counter = Counter(methods)
    method_distribution = dict(method_counter.most_common())

    # ── Format anomalies ────────────────────────────────────────────────────

    malformed_sample = parse_result.malformed_lines[:50]  # Cap at 50 for UI

    # ── Time range ──────────────────────────────────────────────────────────

    time_range = None
    if timestamps:
        sorted_ts = sorted(timestamps)
        time_range = {
            "start": sorted_ts[0].isoformat(),
            "end": sorted_ts[-1].isoformat(),
            "duration_seconds": (sorted_ts[-1] - sorted_ts[0]).total_seconds(),
        }

    # ── Assemble final report ───────────────────────────────────────────────

    return {
        "summary": summary,
        "status_distribution": status_distribution,
        "top_endpoints": top_endpoints,
        "slowest_endpoints": slowest_endpoints,
        "error_analysis": error_analysis,
        "traffic_over_time": traffic_over_time,
        "top_ips": top_ips,
        "method_distribution": method_distribution,
        "time_range": time_range,
        "format_anomalies": parse_result.format_anomalies,
        "malformed_lines": malformed_sample,
        "json_lines_count": parse_result.json_lines,
        "variant_timestamps_count": parse_result.variant_timestamps,
    }


def _percentile(sorted_data: list, p: float) -> float:
    """Compute the p-th percentile from a sorted list."""
    if not sorted_data:
        return 0.0
    k = (len(sorted_data) - 1) * (p / 100)
    f = int(k)
    c = f + 1
    if c >= len(sorted_data):
        return sorted_data[-1]
    return sorted_data[f] + (k - f) * (sorted_data[c] - sorted_data[f])


def _compute_traffic_over_time(timestamps: list) -> dict:
    """
    Bucket timestamps into time windows for charting.

    Auto-selects granularity based on time span:
    - < 2 hours  → per minute
    - < 48 hours → per hour
    - otherwise  → per day
    """
    if not timestamps:
        return {"labels": [], "counts": [], "granularity": "none"}

    sorted_ts = sorted(timestamps)
    span = sorted_ts[-1] - sorted_ts[0]

    if span.total_seconds() < 7200:  # < 2 hours
        granularity = "minute"
        fmt = "%H:%M"
        bucket_fn = lambda dt: dt.replace(second=0, microsecond=0)
    elif span.total_seconds() < 172800:  # < 48 hours
        granularity = "hour"
        fmt = "%m/%d %H:00"
        bucket_fn = lambda dt: dt.replace(minute=0, second=0, microsecond=0)
    else:
        granularity = "day"
        fmt = "%Y-%m-%d"
        bucket_fn = lambda dt: dt.replace(hour=0, minute=0, second=0, microsecond=0)

    buckets = Counter()
    for ts in sorted_ts:
        bucket = bucket_fn(ts)
        buckets[bucket] += 1

    # Sort by time
    sorted_buckets = sorted(buckets.items())
    labels = [b[0].strftime(fmt) for b in sorted_buckets]
    counts = [b[1] for b in sorted_buckets]

    return {
        "labels": labels,
        "counts": counts,
        "granularity": granularity,
    }


def _empty_report(parse_result) -> dict:
    """Return a report structure for files with no valid entries."""
    return {
        "summary": {
            "total_lines": parse_result.total_lines,
            "parsed_entries": 0,
            "malformed_lines": len(parse_result.malformed_lines),
            "blank_lines": parse_result.blank_lines,
            "parse_rate": 0.0,
            "response_time": None,
            "unique_ips": 0,
            "error_count": 0,
            "error_rate": 0.0,
        },
        "status_distribution": {"categories": {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0}, "detailed": {}, "missing": 0},
        "top_endpoints": [],
        "slowest_endpoints": [],
        "error_analysis": {"total_errors": 0, "by_status": {}, "top_error_endpoints": [], "4xx_count": 0, "5xx_count": 0},
        "traffic_over_time": {"labels": [], "counts": [], "granularity": "none"},
        "top_ips": [],
        "method_distribution": {},
        "time_range": None,
        "format_anomalies": parse_result.format_anomalies,
        "malformed_lines": parse_result.malformed_lines[:50],
        "json_lines_count": parse_result.json_lines,
        "variant_timestamps_count": parse_result.variant_timestamps,
    }


def format_cli_report(analysis: dict) -> str:
    """
    Format analysis results as a readable CLI text report.
    """
    lines = []
    s = analysis["summary"]

    lines.append("=" * 72)
    lines.append("  LOG ANALYSIS REPORT")
    lines.append("=" * 72)
    lines.append("")

    # Time range
    if analysis["time_range"]:
        tr = analysis["time_range"]
        lines.append(f"  Time Range: {tr['start']}  -->  {tr['end']}")
        hours = tr["duration_seconds"] / 3600
        lines.append(f"  Duration:   {hours:.1f} hours")
        lines.append("")

    # Summary
    lines.append("--- SUMMARY ----------------------------------------------------")
    lines.append(f"  Total lines:       {s['total_lines']:,}")
    lines.append(f"  Parsed entries:    {s['parsed_entries']:,} ({s['parse_rate']}%)")
    lines.append(f"  Malformed lines:   {s['malformed_lines']:,}")
    lines.append(f"  Blank lines:       {s['blank_lines']:,}")
    lines.append(f"  Unique IPs:        {s['unique_ips']:,}")
    lines.append(f"  Errors:            {s['error_count']:,} ({s['error_rate']}%)")
    lines.append("")

    if s["response_time"]:
        rt = s["response_time"]
        lines.append("--- RESPONSE TIME ----------------------------------------------")
        lines.append(f"  Average:  {rt['avg']:.1f} ms")
        lines.append(f"  Median:   {rt['median']:.1f} ms")
        lines.append(f"  P95:      {rt['p95']:.1f} ms")
        lines.append(f"  P99:      {rt['p99']:.1f} ms")
        lines.append(f"  Min:      {rt['min']:.1f} ms")
        lines.append(f"  Max:      {rt['max']:.1f} ms")
        lines.append("")

    # Status codes
    sd = analysis["status_distribution"]
    lines.append("--- STATUS CODES -----------------------------------------------")
    for cat in ["2xx", "3xx", "4xx", "5xx"]:
        count = sd["categories"][cat]
        if count > 0:
            lines.append(f"  {cat}:  {count:,}")
    if sd["missing"] > 0:
        lines.append(f"  Missing: {sd['missing']:,}")
    lines.append("")

    # Slowest endpoints
    if analysis["slowest_endpoints"]:
        lines.append("--- TOP 10 SLOWEST ENDPOINTS -----------------------------------")
        lines.append(f"  {'Endpoint':<40} {'Avg':>8} {'P95':>8} {'Max':>8} {'Hits':>6}")
        lines.append(f"  {'-' * 40} {'-' * 8} {'-' * 8} {'-' * 8} {'-' * 6}")
        for ep in analysis["slowest_endpoints"]:
            name = ep["endpoint"][:40]
            lines.append(
                f"  {name:<40} {ep['avg_ms']:>7.0f}ms {ep['p95_ms']:>7.0f}ms "
                f"{ep['max_ms']:>7.0f}ms {ep['count']:>6}"
            )
        lines.append("")

    # Top error endpoints
    ea = analysis["error_analysis"]
    if ea["top_error_endpoints"]:
        lines.append("--- TOP ERROR ENDPOINTS ----------------------------------------")
        lines.append(f"  4xx errors: {ea['4xx_count']:,}    5xx errors: {ea['5xx_count']:,}")
        lines.append("")
        for ep in ea["top_error_endpoints"][:10]:
            lines.append(f"  {ep['count']:>6}x  {ep['endpoint']}")
        lines.append("")

    # Top IPs
    if analysis["top_ips"]:
        lines.append("--- TOP 10 IPs -------------------------------------------------")
        for ip_info in analysis["top_ips"]:
            lines.append(f"  {ip_info['count']:>6}x  {ip_info['ip']}")
        lines.append("")

    # Format anomalies
    if analysis["format_anomalies"]:
        lines.append("--- FORMAT ANOMALIES -------------------------------------------")
        for anomaly in analysis["format_anomalies"]:
            lines.append(f"  [!] {anomaly}")
        lines.append("")

    # Malformed lines sample
    if analysis["malformed_lines"]:
        mal_count = s["malformed_lines"]
        lines.append(f"--- MALFORMED LINES ({mal_count:,} total) -----------------------------")
        for ml in analysis["malformed_lines"][:10]:
            content = ml["content"][:80]
            lines.append(f"  Line {ml['line_number']:>6}: {content}")
            lines.append(f"           Reason: {ml['reason']}")
        if mal_count > 10:
            lines.append(f"  ... and {mal_count - 10} more")
        lines.append("")

    lines.append("=" * 72)
    return "\n".join(lines)
