ANSWERS


1. How to Run

Prerequisites: Python 3.10 or newer, and pip.

Step 1 - Install the single dependency (Flask):
    pip install -r requirements.txt

Step 2 - Generate a test log file:
    python scripts/generate_logs.py --lines 10000 --output sample.log

Step 3 - Launch the web dashboard:
    python app.py sample.log

    Then open http://localhost:5000 in your browser.

Alternatively, print a CLI text report to the terminal:
    python app.py sample.log --cli

To analyze your own log file:
    python app.py /path/to/your/server.log

No Docker, no database, no build step. Just Python and Flask.


2. Stack Choice

Chosen stack: Python 3.10+ with Flask for the backend, and Vanilla JavaScript with Chart.js for the frontend.

Why Python:
Python has best-in-class string parsing and regex support, which is critical for a log parser that must handle four or more timestamp formats, multiple response time units, and JSON mixed with plain text. The datetime standard library handles ISO 8601, strptime handles custom formats, and the json module handles JSON lines, all built in with no extra dependencies. Flask is a single dependency (pip install flask) and gives both a web server and a JSON API with minimal boilerplate. Python's generator and iterator patterns make line-by-line parsing memory-efficient even on large files.

Why Vanilla JS and Chart.js instead of React or Vue:
Zero build step. No npm install, no webpack, no node_modules. The dashboard is a single HTML file with a CDN link to Chart.js. Chart.js is battle-tested for exactly this kind of dashboard visualization. For an ops tool you might run on a jump box, keeping dependencies minimal is a feature, not a limitation.

What would have been a worse choice:
Java with Spring Boot would be massively over-engineered for this task. You would need Maven or Gradle, a JDK, XML config, and 50+ transitive dependencies just to serve a webpage. Cold start time alone would be painful. Bash and awk are great for one-off grep pipelines but terrible for structured analysis. You would lose the ability to produce a web dashboard, handle JSON log lines, or compute percentiles cleanly, and error handling would be fragile. C or Rust would be fast, but the development overhead for string parsing, JSON handling, and HTTP serving would be 5 to 10 times that of Python. Totally unnecessary for a tool that parses 100K lines in under a second anyway.


3. One Real Edge Case

Edge case: JSON log lines that use variant field names.

File: log_parser.py, lines 268 through 368 (the _parse_json_line function).

When someone changes the logging config midway (as described in the spec), they might switch from plain text to a JSON logger. But different JSON loggers use different field names. One might use "timestamp", another uses "time" or "ts". One uses "path", another uses "url" or "request_uri".

The _parse_json_line function handles this by trying multiple candidate field names for each semantic field. For timestamp detection, at line 288, it iterates through "timestamp", "time", "ts", "datetime", "date", and "@timestamp". For IP detection, at line 305, it tries "ip", "client_ip", "remote_addr", "clientip", "source_ip", and "remote_address". The same approach is used for method, path, status, and response time fields.

It also handles numeric timestamps in JSON (Unix epoch) versus string timestamps, and detects when a response time value is suspiciously small (less than 10) and likely in seconds rather than milliseconds, converting accordingly.

Without this handling, a JSON line like {"time": "2024-03-15T14:23:01Z", "client_ip": "10.0.0.1", "http_method": "GET", "url": "/api/health", "status_code": 200, "duration": 0.055} would fail to parse entirely. The tool would report it as malformed and drop all data from the JSON-format section of the log, silently losing potentially thousands of entries. With the handling, it correctly extracts all fields and normalizes the response time from seconds to milliseconds.


4. AI Usage

I used Gemini (via the Antigravity coding assistant) for the entire development process. Here is the breakdown:

Architecture design: Asked for a plan covering the parser, analyzer, Flask app, dashboard, and generator. The AI proposed the full file structure and component breakdown.

log_parser.py: AI generated the multi-format parser with timestamp patterns, response time parsing, and JSON line handling.

analyzer.py: AI wrote the statistical analysis engine including percentile computation and traffic-over-time bucketing.

app.py: AI generated the Flask entry point with CLI and web dual mode.

templates/index.html and static/style.css: AI designed the dashboard UI with Chart.js charts and dark-mode styling.

scripts/generate_logs.py: AI wrote the test data generator with weighted deviation rates.

tests/test_parser.py: AI generated comprehensive unit tests.

README.md and ANSWERS.md: AI drafted both documents.

One thing I changed about the AI output and why:

The AI's initial implementation of the _parse_standard_line function extracted the status code using a simple regex search across the entire line. This was incorrect because it would match numbers that look like status codes but appear in the IP address (for example, 192.168.1.200 where the 200 at the end looks like a status code) or in the path (for example, /api/error/500).

I had the AI restructure the function to first find the method and path segment, then search for the status code only in the text after the path. This is implemented at line 226 in log_parser.py, where after_path is set to the remainder of the line after the method+path match, and the status code regex is applied only to that substring.

Without this positional constraint, a request to GET /api/error/500 200 42ms would incorrectly report status 500 instead of 200, because 500 appears first in the line. With the fix, the parser correctly skips past the path and finds the real status code.


5. Honest Gap

The traffic-over-time bucketing does not handle timezone-mixed logs well.

Currently, the analyzer sorts all timestamps and buckets them by minute, hour, or day. But if a log file contains timestamps in different timezones (some in UTC, some in +05:30, some as bare epochs), the chart can show misleading traffic patterns. A request logged at 14:00Z and one at 14:00+05:30 are actually 5.5 hours apart, but if the bucketing format strips timezone info, they appear in the same bucket.

With another day, I would:
1. Normalize all timestamps to UTC during parsing. The parser already converts to datetime with timezone info, but the bucketing format string does not account for this consistently.
2. Add a timezone-aware bucketing function that converts everything to UTC before creating the time-series labels.
3. Add a visual indicator on the dashboard showing when mixed timezones are detected, so the user knows the time axis may have slight distortions.
4. Add more integration tests that specifically test multi-timezone log files.

Another gap is that the dashboard currently loads all analysis data in a single /api/data response. For very large files with 100K or more lines, this JSON payload could be several MB. Pagination or streaming would be better for production, but for the scope of this assessment the single-load approach works fine.
