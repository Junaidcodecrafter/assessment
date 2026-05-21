"""
test_parser.py — Unit tests for the log parser.

Tests all format variants, edge cases, and graceful degradation.
Run with: python -m pytest tests/test_parser.py -v
"""

import os
import sys
import tempfile
import pytest

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from log_parser import (
    parse_log_file,
    _parse_timestamp,
    _parse_response_time,
    _parse_standard_line,
    _parse_json_line,
    _is_continuation_line,
)


# ═══════════════════════════════════════════════════════════════════════════════
# Timestamp parsing
# ═══════════════════════════════════════════════════════════════════════════════


class TestTimestampParsing:
    def test_iso_8601(self):
        dt, ts_type, _ = _parse_timestamp("2024-03-15T14:23:01Z some text")
        assert ts_type == "iso"
        assert dt is not None
        assert dt.year == 2024
        assert dt.month == 3
        assert dt.day == 15

    def test_iso_8601_with_offset(self):
        dt, ts_type, _ = _parse_timestamp("2024-03-15T14:23:01+05:30 data")
        assert ts_type == "iso"
        assert dt is not None

    def test_slash_format(self):
        dt, ts_type, _ = _parse_timestamp("2024/03/15 14:23:01 rest")
        assert ts_type == "slash"
        assert dt is not None
        assert dt.month == 3

    def test_human_format(self):
        dt, ts_type, _ = _parse_timestamp("15-Mar-2024 14:23:01 rest")
        assert ts_type == "human"
        assert dt is not None
        assert dt.day == 15

    def test_epoch_format(self):
        dt, ts_type, _ = _parse_timestamp("1710512581 rest")
        assert ts_type == "epoch"
        assert dt is not None
        assert dt.year == 2024

    def test_epoch_milliseconds(self):
        dt, ts_type, _ = _parse_timestamp("1710512581000 rest")
        assert ts_type == "epoch"
        assert dt is not None

    def test_no_timestamp(self):
        dt, ts_type, remaining = _parse_timestamp("no timestamp here")
        assert dt is None
        assert ts_type == "unknown"


# ═══════════════════════════════════════════════════════════════════════════════
# Response time parsing
# ═══════════════════════════════════════════════════════════════════════════════


class TestResponseTimeParsing:
    def test_milliseconds(self):
        assert _parse_response_time("142ms") == 142.0

    def test_seconds(self):
        result = _parse_response_time("0.142s")
        assert abs(result - 142.0) < 0.1

    def test_bare_number(self):
        assert _parse_response_time("142") == 142.0

    def test_microseconds(self):
        result = _parse_response_time("500us")
        assert abs(result - 0.5) < 0.01

    def test_invalid(self):
        assert _parse_response_time("abc") is None

    def test_float_ms(self):
        assert _parse_response_time("123.45ms") == 123.45


# ═══════════════════════════════════════════════════════════════════════════════
# Standard line parsing
# ═══════════════════════════════════════════════════════════════════════════════


class TestStandardLineParsing:
    def test_basic_line(self):
        entry = _parse_standard_line(
            "2024-03-15T14:23:01Z 192.168.1.42 GET /api/users 200 142ms", 1
        )
        assert entry is not None
        assert entry.ip == "192.168.1.42"
        assert entry.method == "GET"
        assert entry.path == "/api/users"
        assert entry.status == 200
        assert entry.response_time_ms == 142.0

    def test_line_with_leading_spaces(self):
        entry = _parse_standard_line(
            "  2024-03-15T14:23:04Z 192.168.1.42 GET /api/users/12 200 53ms", 1
        )
        assert entry is not None
        assert entry.method == "GET"
        assert entry.path == "/api/users/12"

    def test_missing_status_dash(self):
        entry = _parse_standard_line(
            "2024-03-15T14:23:01Z 192.168.1.42 GET /api/users - 142ms", 1
        )
        assert entry is not None
        assert entry.status is None
        assert entry.method == "GET"

    def test_extra_fields(self):
        entry = _parse_standard_line(
            '2024-03-15T14:23:01Z 192.168.1.42 GET /api/users 200 142ms "Mozilla/5.0" "https://ref.com"',
            1,
        )
        assert entry is not None
        assert entry.status == 200
        assert entry.response_time_ms == 142.0

    def test_slash_timestamp(self):
        entry = _parse_standard_line(
            "2024/03/15 14:23:01 192.168.1.42 POST /api/login 401 89ms", 1
        )
        assert entry is not None
        assert entry.method == "POST"
        assert entry.status == 401
        assert entry.format_type == "variant"

    def test_response_time_seconds(self):
        entry = _parse_standard_line(
            "2024-03-15T14:23:01Z 192.168.1.42 GET /api/users 200 0.142s", 1
        )
        assert entry is not None
        assert abs(entry.response_time_ms - 142.0) < 0.1

    def test_bare_response_time(self):
        entry = _parse_standard_line(
            "2024-03-15T14:23:01Z 192.168.1.42 GET /api/users 200 142", 1
        )
        assert entry is not None
        assert entry.response_time_ms == 142.0

    def test_no_method_returns_none(self):
        entry = _parse_standard_line("just some random text", 1)
        assert entry is None


# ═══════════════════════════════════════════════════════════════════════════════
# JSON line parsing
# ═══════════════════════════════════════════════════════════════════════════════


class TestJsonLineParsing:
    def test_standard_json(self):
        line = '{"timestamp":"2024-03-15T14:23:01Z","ip":"10.0.0.1","method":"GET","path":"/api/users","status":200,"response_time_ms":55}'
        entry = _parse_json_line(line, 1)
        assert entry is not None
        assert entry.method == "GET"
        assert entry.path == "/api/users"
        assert entry.status == 200
        assert entry.response_time_ms == 55
        assert entry.format_type == "json"

    def test_json_variant_field_names(self):
        line = '{"time":"2024-03-15T14:23:01Z","client_ip":"10.0.0.1","http_method":"POST","url":"/api/login","status_code":401,"duration":89}'
        entry = _parse_json_line(line, 1)
        assert entry is not None
        assert entry.method == "POST"
        assert entry.path == "/api/login"
        assert entry.status == 401

    def test_json_missing_required_fields(self):
        line = '{"timestamp":"2024-03-15T14:23:01Z","level":"INFO","message":"healthy"}'
        entry = _parse_json_line(line, 1)
        assert entry is None  # No method/path

    def test_invalid_json(self):
        entry = _parse_json_line("{broken json", 1)
        assert entry is None


# ═══════════════════════════════════════════════════════════════════════════════
# Continuation line detection
# ═══════════════════════════════════════════════════════════════════════════════


class TestContinuationLine:
    def test_java_stack_trace(self):
        assert _is_continuation_line("\tat com.example.Class.method(Class.java:42)") is True

    def test_python_traceback(self):
        assert _is_continuation_line("  File \"/app/server.py\", line 89") is True

    def test_caused_by(self):
        assert _is_continuation_line("Caused by: java.sql.SQLException") is True

    def test_normal_line(self):
        assert _is_continuation_line("2024-03-15T14:23:01Z GET /api") is False


# ═══════════════════════════════════════════════════════════════════════════════
# Full file parsing
# ═══════════════════════════════════════════════════════════════════════════════


class TestFullFileParsing:
    def _write_temp_file(self, content: str) -> str:
        """Write content to a temp file and return its path."""
        fd, path = tempfile.mkstemp(suffix=".log")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def test_mixed_format_file(self):
        content = """2024-03-15T14:23:01Z 192.168.1.42 GET /api/users 200 142ms
2024/03/15 14:23:02 10.0.0.7 POST /api/login 401 89ms
{"timestamp":"2024-03-15T14:23:03Z","ip":"10.0.0.1","method":"GET","path":"/api/health","status":200,"response_time_ms":5}
15-Mar-2024 14:23:04 192.168.1.42 GET /api/users/12 200 53ms
1710512581 10.0.0.7 DELETE /api/users/5 204 30ms
"""
        path = self._write_temp_file(content)
        try:
            result = parse_log_file(path)
            assert result.total_lines == 6  # 5 lines + trailing newline = 6 lines, but last is blank
            assert len(result.entries) == 5
            assert len(result.malformed_lines) == 0
        finally:
            os.unlink(path)

    def test_empty_file(self):
        path = self._write_temp_file("")
        try:
            result = parse_log_file(path)
            assert result.total_lines == 0
            assert len(result.entries) == 0
            assert len(result.malformed_lines) == 0
        finally:
            os.unlink(path)

    def test_all_malformed(self):
        content = """just some text
another random line
=== restart ===

more garbage
"""
        path = self._write_temp_file(content)
        try:
            result = parse_log_file(path)
            assert len(result.entries) == 0
            assert len(result.malformed_lines) > 0
            assert result.blank_lines >= 1
        finally:
            os.unlink(path)

    def test_missing_status_codes(self):
        content = """2024-03-15T14:23:01Z 192.168.1.42 GET /api/users - 142ms
2024-03-15T14:23:02Z 10.0.0.7 POST /api/login 200 89ms
"""
        path = self._write_temp_file(content)
        try:
            result = parse_log_file(path)
            assert len(result.entries) == 2
            missing = [e for e in result.entries if e.status is None]
            assert len(missing) == 1
        finally:
            os.unlink(path)

    def test_file_not_found(self):
        with pytest.raises(FileNotFoundError):
            parse_log_file("/nonexistent/file.log")

    def test_stack_traces_captured_as_malformed(self):
        content = """2024-03-15T14:23:01Z 192.168.1.42 GET /api/users 500 3200ms
\tat com.example.Controller.handle(Controller.java:55)
\tat com.example.Router.route(Router.java:120)
Caused by: java.lang.NullPointerException
2024-03-15T14:23:02Z 10.0.0.7 GET /api/health 200 5ms
"""
        path = self._write_temp_file(content)
        try:
            result = parse_log_file(path)
            assert len(result.entries) == 2  # Two valid lines
            assert len(result.malformed_lines) == 3  # Three stack trace lines
        finally:
            os.unlink(path)

    def test_large_line_count(self):
        """Ensure parser handles many lines without error."""
        lines = [
            f"2024-03-15T14:23:{i % 60:02d}Z 192.168.1.{i % 255} GET /api/item/{i} 200 {50 + i % 200}ms"
            for i in range(1000)
        ]
        content = "\n".join(lines) + "\n"
        path = self._write_temp_file(content)
        try:
            result = parse_log_file(path)
            assert len(result.entries) == 1000
            assert len(result.malformed_lines) == 0
        finally:
            os.unlink(path)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
