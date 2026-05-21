"""
log_parser.py — Multi-format server log parser.

Reads a log file line-by-line and extracts structured records.
Handles multiple timestamp formats, response time units, missing fields,
JSON-formatted lines, and malformed entries without crashing.
"""

import re
import json
from datetime import datetime, timezone
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class LogEntry:
    """A single parsed log entry."""
    line_number: int
    timestamp: Optional[datetime] = None
    ip: Optional[str] = None
    method: Optional[str] = None
    path: Optional[str] = None
    status: Optional[int] = None
    response_time_ms: Optional[float] = None
    extra: Optional[str] = None
    raw: str = ""
    format_type: str = "standard"  # "standard", "json", "variant"


@dataclass
class ParseResult:
    """Complete result from parsing a log file."""
    entries: list = field(default_factory=list)
    malformed_lines: list = field(default_factory=list)
    total_lines: int = 0
    blank_lines: int = 0
    json_lines: int = 0
    variant_timestamps: int = 0
    format_anomalies: list = field(default_factory=list)


# ── Timestamp parsing ──────────────────────────────────────────────────────────

# Pre-compiled patterns for timestamp extraction (ordered by likelihood)
TIMESTAMP_PATTERNS = [
    # ISO 8601: 2024-03-15T14:23:01Z or 2024-03-15T14:23:01+00:00
    (
        re.compile(
            r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
        ),
        "iso",
    ),
    # Slash-separated: 2024/03/15 14:23:01
    (
        re.compile(r"(\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})"),
        "slash",
    ),
    # Human: 15-Mar-2024 14:23:01
    (
        re.compile(r"(\d{1,2}-[A-Za-z]{3}-\d{4}\s+\d{2}:\d{2}:\d{2})"),
        "human",
    ),
    # Unix epoch: just a big number at the start of line
    (
        re.compile(r"^(\d{10,13})\b"),
        "epoch",
    ),
    # Bracket-enclosed common log format: [15/Mar/2024:14:23:01 +0000]
    (
        re.compile(r"\[(\d{1,2}/[A-Za-z]{3}/\d{4}:\d{2}:\d{2}:\d{2}\s*[+-]?\d{0,4})\]"),
        "clf",
    ),
]


def _parse_timestamp(raw: str) -> tuple[Optional[datetime], str, str]:
    """
    Try to extract and parse a timestamp from a raw line.

    Returns:
        (datetime or None, timestamp_type, remaining_line)
    """
    for pattern, ts_type in TIMESTAMP_PATTERNS:
        match = pattern.search(raw)
        if match:
            ts_str = match.group(1)
            remaining = raw[:match.start()] + raw[match.end():]
            remaining = remaining.strip()
            try:
                dt = _convert_timestamp(ts_str, ts_type)
                return dt, ts_type, remaining
            except (ValueError, OSError):
                continue
    return None, "unknown", raw


def _convert_timestamp(ts_str: str, ts_type: str) -> datetime:
    """Convert a timestamp string to a datetime object."""
    if ts_type == "iso":
        # Handle Z suffix and various ISO formats
        cleaned = ts_str.replace("Z", "+00:00")
        # Python's fromisoformat handles most ISO 8601 variants
        return datetime.fromisoformat(cleaned)

    elif ts_type == "slash":
        return datetime.strptime(ts_str, "%Y/%m/%d %H:%M:%S").replace(
            tzinfo=timezone.utc
        )

    elif ts_type == "human":
        return datetime.strptime(ts_str, "%d-%b-%Y %H:%M:%S").replace(
            tzinfo=timezone.utc
        )

    elif ts_type == "epoch":
        epoch_val = int(ts_str)
        # Handle millisecond epochs (13 digits)
        if epoch_val > 1e12:
            epoch_val = epoch_val / 1000
        return datetime.fromtimestamp(epoch_val, tz=timezone.utc)

    elif ts_type == "clf":
        # Strip timezone offset for parsing, then handle manually
        cleaned = ts_str.strip()
        # Try with timezone
        try:
            return datetime.strptime(cleaned, "%d/%b/%Y:%H:%M:%S %z")
        except ValueError:
            # Try without timezone
            cleaned = re.sub(r"\s*[+-]\d{4}$", "", cleaned)
            return datetime.strptime(cleaned, "%d/%b/%Y:%H:%M:%S").replace(
                tzinfo=timezone.utc
            )

    raise ValueError(f"Unknown timestamp type: {ts_type}")


# ── Response time parsing ──────────────────────────────────────────────────────

RESPONSE_TIME_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(ms|s|us|μs)?\b"
)


def _parse_response_time(token: str) -> Optional[float]:
    """
    Parse a response time token into milliseconds.

    Handles: 142ms, 0.142s, 142, 500us, etc.
    """
    match = RESPONSE_TIME_PATTERN.match(token.strip())
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2)

    if unit == "s":
        return value * 1000.0
    elif unit in ("us", "μs"):
        return value / 1000.0
    else:
        # "ms" or bare number — assume milliseconds
        return value


# ── IP address detection ───────────────────────────────────────────────────────

IP_PATTERN = re.compile(
    r"\b(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\b"
)

IPV6_PATTERN = re.compile(
    r"\b((?:[0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{1,4}|::(?:[0-9a-fA-F]{1,4}:){0,5}[0-9a-fA-F]{1,4})\b"
)

# ── HTTP method + path ────────────────────────────────────────────────────────

HTTP_METHODS = {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS", "CONNECT", "TRACE"}

METHOD_PATH_PATTERN = re.compile(
    r"\b(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS|CONNECT|TRACE)\s+(\S+)"
)

# ── Status code ────────────────────────────────────────────────────────────────

STATUS_PATTERN = re.compile(r"\b([1-5]\d{2})\b")


def _parse_standard_line(line: str, line_number: int) -> Optional[LogEntry]:
    """
    Parse a standard-format log line.

    Expected shape:
        2024-03-15T14:23:01Z 192.168.1.42 GET /api/users 200 142ms
    But handles many deviations.
    """
    entry = LogEntry(line_number=line_number, raw=line)

    # 1. Extract timestamp
    ts, ts_type, remainder = _parse_timestamp(line)
    entry.timestamp = ts
    if ts_type not in ("iso", "unknown"):
        entry.format_type = "variant"

    # 2. Extract IP
    ip_match = IP_PATTERN.search(remainder)
    if ip_match:
        entry.ip = ip_match.group(1)
    else:
        ip6_match = IPV6_PATTERN.search(remainder)
        if ip6_match:
            entry.ip = ip6_match.group(1)

    # 3. Extract method + path
    mp_match = METHOD_PATH_PATTERN.search(remainder)
    if mp_match:
        entry.method = mp_match.group(1)
        entry.path = mp_match.group(2)
    else:
        # Can't find method+path — this isn't a valid log line
        return None

    # 4. Extract status code
    #    Find status code AFTER the method+path segment
    after_path = remainder[mp_match.end():] if mp_match else remainder
    status_match = STATUS_PATTERN.search(after_path)
    if status_match:
        entry.status = int(status_match.group(1))
    else:
        # Check for dash placeholder
        if re.search(r"\s-\s", after_path) or after_path.strip().startswith("-"):
            entry.status = None  # Explicitly missing
        else:
            entry.status = None

    # 5. Extract response time
    #    Look for response time patterns after the status code position
    if status_match:
        after_status = after_path[status_match.end():]
    else:
        after_status = after_path

    # Try to find response time in remaining tokens
    tokens = after_status.strip().split()
    for token in tokens:
        rt = _parse_response_time(token)
        if rt is not None:
            entry.response_time_ms = rt
            break

    # 6. Capture extra fields (everything remaining)
    #    This catches user agents, referrers, etc.
    if tokens:
        rt_found = False
        extra_parts = []
        for token in tokens:
            if not rt_found and _parse_response_time(token) is not None:
                rt_found = True
                continue
            extra_parts.append(token)
        if extra_parts:
            entry.extra = " ".join(extra_parts)

    return entry


def _parse_json_line(line: str, line_number: int) -> Optional[LogEntry]:
    """
    Parse a JSON-formatted log line.

    Tries to map common JSON log fields to our standard schema.
    """
    try:
        data = json.loads(line.strip())
    except (json.JSONDecodeError, ValueError):
        return None

    if not isinstance(data, dict):
        return None

    entry = LogEntry(line_number=line_number, raw=line, format_type="json")

    # Map common field names (case-insensitive lookup)
    lower_data = {k.lower(): v for k, v in data.items()}

    # Timestamp
    for key in ("timestamp", "time", "ts", "datetime", "date", "@timestamp"):
        val = lower_data.get(key)
        if val:
            if isinstance(val, (int, float)):
                try:
                    epoch_val = val
                    if epoch_val > 1e12:
                        epoch_val = epoch_val / 1000
                    entry.timestamp = datetime.fromtimestamp(epoch_val, tz=timezone.utc)
                except (OSError, ValueError):
                    pass
            elif isinstance(val, str):
                ts, _, _ = _parse_timestamp(val)
                entry.timestamp = ts
            break

    # IP
    for key in ("ip", "client_ip", "remote_addr", "clientip", "source_ip", "remote_address"):
        val = lower_data.get(key)
        if val and isinstance(val, str):
            entry.ip = val.strip()
            break

    # Method
    for key in ("method", "http_method", "request_method", "verb"):
        val = lower_data.get(key)
        if val and isinstance(val, str) and val.upper() in HTTP_METHODS:
            entry.method = val.upper()
            break

    # Path
    for key in ("path", "url", "uri", "request_path", "endpoint", "request_uri", "request"):
        val = lower_data.get(key)
        if val and isinstance(val, str):
            # If it's a full "GET /path" string, split it
            parts = val.split()
            if len(parts) == 2 and parts[0].upper() in HTTP_METHODS:
                if not entry.method:
                    entry.method = parts[0].upper()
                entry.path = parts[1]
            else:
                entry.path = val.strip()
            break

    # Status
    for key in ("status", "status_code", "response_code", "http_status", "statuscode"):
        val = lower_data.get(key)
        if val is not None:
            try:
                code = int(val)
                if 100 <= code <= 599:
                    entry.status = code
            except (ValueError, TypeError):
                if str(val).strip() != "-":
                    entry.status = None
            break

    # Response time
    for key in ("response_time", "duration", "elapsed", "response_time_ms",
                "latency", "time_taken", "duration_ms", "request_time"):
        val = lower_data.get(key)
        if val is not None:
            if isinstance(val, (int, float)):
                # Check if the key suggests seconds
                if "ms" in key:
                    entry.response_time_ms = float(val)
                elif val < 10:
                    # Small values likely seconds
                    entry.response_time_ms = float(val) * 1000
                else:
                    entry.response_time_ms = float(val)
            elif isinstance(val, str):
                rt = _parse_response_time(val)
                if rt is not None:
                    entry.response_time_ms = rt
            break

    # We need at least a method and path to consider this valid
    if entry.method and entry.path:
        return entry
    return None


def _is_continuation_line(line: str) -> bool:
    """
    Detect lines that are continuations of multi-line entries
    (stack traces, wrapped output, etc.)
    """
    stripped = line.strip()
    # Common stack trace patterns
    if stripped.startswith("at "):
        return True
    if stripped.startswith("Caused by:"):
        return True
    if stripped.startswith("..."):
        return True
    # Java/Python traceback indicators
    if re.match(r"^\s+(File|at|\.{3})", line):
        return True
    # Lines starting with whitespace that look like trace continuations
    if line.startswith("\t") and not any(c.isdigit() for c in line[:5]):
        return True
    return False


def parse_log_file(filepath: str) -> ParseResult:
    """
    Parse an entire log file, returning structured results.

    This is the main entry point. It:
    - Reads the file line-by-line
    - Detects JSON vs standard format per line
    - Handles malformed lines gracefully
    - Tracks statistics about format anomalies

    Args:
        filepath: Path to the log file.

    Returns:
        ParseResult with entries, malformed lines, and statistics.
    """
    result = ParseResult()

    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            for line_number, raw_line in enumerate(f, start=1):
                result.total_lines += 1
                line = raw_line.rstrip("\n\r")

                # ── Skip blank lines ──
                if not line.strip():
                    result.blank_lines += 1
                    continue

                # ── Skip continuation / stack trace lines ──
                if _is_continuation_line(line):
                    result.malformed_lines.append({
                        "line_number": line_number,
                        "content": line,
                        "reason": "stack trace / continuation line",
                    })
                    continue

                # ── Try JSON first ──
                stripped = line.strip()
                if stripped.startswith("{"):
                    entry = _parse_json_line(stripped, line_number)
                    if entry:
                        result.entries.append(entry)
                        result.json_lines += 1
                        continue
                    else:
                        result.malformed_lines.append({
                            "line_number": line_number,
                            "content": line,
                            "reason": "JSON parse failed or missing required fields",
                        })
                        continue

                # ── Try standard/variant format ──
                entry = _parse_standard_line(line, line_number)
                if entry:
                    result.entries.append(entry)
                    if entry.format_type == "variant":
                        result.variant_timestamps += 1
                else:
                    result.malformed_lines.append({
                        "line_number": line_number,
                        "content": line,
                        "reason": "could not extract HTTP method and path",
                    })

    except FileNotFoundError:
        raise FileNotFoundError(f"Log file not found: {filepath}")
    except PermissionError:
        raise PermissionError(f"Permission denied reading: {filepath}")

    # ── Record format anomalies ──
    if result.json_lines > 0:
        result.format_anomalies.append(
            f"Found {result.json_lines} JSON-formatted lines mixed with standard log format"
        )
    if result.variant_timestamps > 0:
        result.format_anomalies.append(
            f"Found {result.variant_timestamps} lines with non-ISO timestamp formats"
        )
    if result.blank_lines > 0:
        result.format_anomalies.append(
            f"Found {result.blank_lines} blank lines"
        )
    missing_status = sum(1 for e in result.entries if e.status is None)
    if missing_status > 0:
        result.format_anomalies.append(
            f"Found {missing_status} entries with missing or invalid status codes"
        )
    missing_rt = sum(1 for e in result.entries if e.response_time_ms is None)
    if missing_rt > 0:
        result.format_anomalies.append(
            f"Found {missing_rt} entries with missing response times"
        )

    return result
