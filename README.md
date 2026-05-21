# Log Analyzer

A robust server log analysis tool that parses multi-format log files and produces an interactive web dashboard with traffic insights, error patterns, performance metrics, and anomaly detection.

**Designed to degrade gracefully** — never crashes on malformed input, always surfaces format anomalies, never silently drops data.

![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue)
![Flask](https://img.shields.io/badge/flask-3.0+-green)

## Quick Start

### Prerequisites

- **Python 3.10+** (check with `python --version`)
- **pip** (comes with Python)

### Install & Run

```bash
# 1. Install dependencies (only Flask)
pip install -r requirements.txt

# 2. Generate a sample log file for testing
python scripts/generate_logs.py --lines 10000 --output sample.log

# 3. Launch the web dashboard
python app.py sample.log
```

Then open **http://localhost:5000** in your browser.

### CLI Mode

For a text-based report printed to stdout:

```bash
python app.py sample.log --cli
```

### Custom Port

```bash
python app.py sample.log --port 8080
```

## Features

### Web Dashboard
- **KPI Cards** — Total requests, error rate, avg response time, unique IPs, malformed line count
- **Traffic Over Time** — Interactive line chart with auto-scaling granularity (minute/hour/day)
- **Status Code Distribution** — Doughnut chart with 2xx/3xx/4xx/5xx breakdown
- **HTTP Method Distribution** — Visual breakdown of GET/POST/PUT/DELETE/etc.
- **Top 10 Slowest Endpoints** — Table with avg, P95, max response times
- **Top Error Endpoints** — Ranked by error count with 4xx/5xx split
- **Top Endpoints** — Horizontal bar chart of most-hit paths
- **Top IP Addresses** — Most active requesters
- **Format Anomalies** — Surfaced warnings about mixed formats, variant timestamps, missing fields
- **Malformed Lines** — Browsable list with line numbers and failure reasons

### Parser Robustness
- **4 timestamp formats**: ISO 8601, slash-separated, human-readable, Unix epoch
- **3 response time units**: milliseconds (`142ms`), seconds (`0.142s`), bare numbers (`142`)
- **JSON log lines**: Auto-detected and parsed with flexible field name mapping
- **Missing/dash status codes**: Tracked as `None`, counted separately
- **Extra fields**: User agents, referrers with quoted spaces — captured without breaking parsing
- **Stack traces**: Detected and classified as malformed, not treated as log entries
- **Blank lines**: Counted and skipped cleanly
- **Partial writes / binary garbage**: Captured as malformed with reason

## Test Data Generator

Generate realistic log files with configurable deviation rates:

```bash
# Default: 10,000 lines
python scripts/generate_logs.py

# Custom options
python scripts/generate_logs.py --lines 50000 --output large_test.log --seed 42
```

The generator produces:
- ~88% standard log lines
- ~3% variant timestamp formats
- ~2% different response time units
- ~1% missing status codes
- ~2% lines with extra fields (user agents, referrers)
- ~1.5% JSON-formatted lines
- ~2.5% malformed lines (blank, stack traces, partial writes, garbage)

## Running Tests

```bash
pip install pytest
python -m pytest tests/ -v
```

## Project Structure

```
├── app.py                  # Flask entry point + CLI mode
├── log_parser.py           # Multi-format log parser
├── analyzer.py             # Statistical analysis engine
├── requirements.txt        # Dependencies (Flask only)
├── templates/
│   └── index.html          # Dashboard UI (Chart.js)
├── static/
│   └── style.css           # Dark-mode dashboard styles
├── scripts/
│   └── generate_logs.py    # Test data generator
├── tests/
│   └── test_parser.py      # Parser unit tests
├── README.md               # This file
└── ANSWERS.md              # Assessment answers
```

## Architecture

```
Log File → Parser (log_parser.py) → Analyzer (analyzer.py) → Flask App (app.py) → Dashboard (templates/)
                ↓
        Malformed Lines Collector (never crashes, always reports)
```

The parser reads line-by-line, attempting JSON detection first (lines starting with `{`), then trying the standard format parser with multi-pattern timestamp extraction. Every line either produces a structured entry or gets recorded as malformed with a reason. The analyzer then computes aggregate statistics, and the Flask app serves both a JSON API and the dashboard HTML.
