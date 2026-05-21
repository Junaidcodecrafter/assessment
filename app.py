"""
app.py — Flask entry point for the Log Analyzer dashboard.

Usage:
    python app.py <logfile>            # Start web dashboard (default)
    python app.py <logfile> --cli      # Print CLI text report
    python app.py <logfile> --port 8080  # Custom port
"""

import sys
import os
import json
import argparse
from datetime import datetime

from flask import Flask, render_template, jsonify

from log_parser import parse_log_file
from analyzer import analyze, format_cli_report


app = Flask(__name__)

# Global analysis data (populated on startup)
_analysis_data = {}
_log_filename = ""
_parse_time_ms = 0


@app.route("/")
def dashboard():
    """Serve the main dashboard page."""
    return render_template(
        "index.html",
        filename=_log_filename,
        parse_time_ms=_parse_time_ms,
    )


@app.route("/api/data")
def api_data():
    """Return the full analysis as JSON."""
    return jsonify(_analysis_data)


def main():
    parser = argparse.ArgumentParser(
        description="Log Analyzer — Parse server logs and produce useful insights.",
        epilog="Example: python app.py server.log",
    )
    parser.add_argument(
        "logfile",
        help="Path to the log file to analyze",
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Print text report to stdout instead of starting web dashboard",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=5000,
        help="Port for the web dashboard (default: 5000)",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host to bind the web dashboard (default: 127.0.0.1)",
    )

    args = parser.parse_args()

    # Validate file exists
    if not os.path.isfile(args.logfile):
        print(f"Error: File not found: {args.logfile}", file=sys.stderr)
        sys.exit(1)

    global _analysis_data, _log_filename, _parse_time_ms

    _log_filename = os.path.basename(args.logfile)
    file_size = os.path.getsize(args.logfile)

    print(f"[*] Parsing: {args.logfile} ({_format_size(file_size)})")

    # Parse and analyze
    start = datetime.now()
    parse_result = parse_log_file(args.logfile)
    _analysis_data = analyze(parse_result)
    elapsed = (datetime.now() - start).total_seconds() * 1000
    _parse_time_ms = round(elapsed, 1)

    summary = _analysis_data["summary"]
    print(f"[OK] Parsed {summary['parsed_entries']:,} entries from {summary['total_lines']:,} lines in {_parse_time_ms:.0f}ms")
    if summary["malformed_lines"] > 0:
        print(f"[!] {summary['malformed_lines']:,} malformed lines detected")

    if args.cli:
        # CLI mode — print text report
        report = format_cli_report(_analysis_data)
        print(report)
    else:
        # Web dashboard mode
        print(f"\n[>] Dashboard: http://{args.host}:{args.port}")
        print(f"   Press Ctrl+C to stop\n")
        app.run(host=args.host, port=args.port, debug=False)


def _format_size(size_bytes: int) -> str:
    """Format byte size as human-readable string."""
    for unit in ("B", "KB", "MB", "GB"):
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} TB"


if __name__ == "__main__":
    main()
