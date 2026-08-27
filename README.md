# App Log Correlator

[![Portfolio Projects](https://img.shields.io/badge/Portfolio-Projects-2088FF?style=flat-square&logo=github&logoColor=white)](https://github.com/users/hanaanmir17/projects/2)
[![CI](https://github.com/hanaanmir17/app-log-correlator/actions/workflows/ci.yml/badge.svg)](https://github.com/hanaanmir17/app-log-correlator/actions/workflows/ci.yml)

A web tool for analyzing application-level error logs: it parses mixed-format
log files, groups repeating errors into clusters by normalizing away their
dynamic details, visualizes when clusters spike over time, and attaches
plain-language root-cause hints for common failure patterns.

This is built for application/service logs (structured JSON logging or
plain-text service logs) — not web-server access logs.

## Features

- **Dual-format parsing** — each line is tried as a structured JSON log
  record first, then falls back to a plain-text regex format. Lines that
  match neither format are counted and surfaced, never silently dropped.
- **Error signature clustering** — messages and stack traces are normalized
  (numbers, UUIDs, timestamps, IPs, paths, and other dynamic values are
  stripped out) so that many occurrences of "the same underlying error" with
  different order IDs, ports, or timestamps collapse into a single cluster,
  with an occurrence count and first/last-seen timestamps.
- **Dashboard** — total lines processed, parse-failure count, a level
  breakdown (ERROR/WARN/INFO/...), the top error clusters (with an example
  raw message, expandable to every instance), and an occurrences-over-time
  chart for the top clusters so spikes are visually obvious.
- **Root-cause hinting** — a small heuristic checks each cluster's normalized
  message against common failure patterns (timeout, connection refused,
  null/undefined reference, permission denied, out of memory, rate limit)
  and attaches a plain-language likely cause. If nothing matches, the hint
  is left blank rather than guessing.
- **Sample log generator** — `generate_sample_logs.py` produces a realistic
  synthetic log file mixing several services, both line formats, and several
  distinct recurring error signatures, including an injected spike (one
  error signature suddenly repeating for a couple of minutes) so the tool is
  easy to demo end-to-end.

## Supported log formats

Each line in the uploaded file must be **one** of the following.

**1. Structured JSON** (one JSON object per line):

```json
{"timestamp": "2024-01-15T10:23:01Z", "level": "ERROR", "service": "checkout-api", "message": "Connection timeout to payment-gateway", "stack": "TimeoutError: request timed out\n    at PaymentClient.charge (payment_client.py:82)"}
```

Recognized fields: `timestamp` (or `time`/`@timestamp`), `level` (or
`severity`), `service` (or `app`/`component`), `message` (or `msg`,
required), and an optional `stack` (or `stacktrace`/`exception`).

**2. Plain text**, of the form `<timestamp> <LEVEL> [<service>] <message>`:

```
2024-01-15T10:23:01Z ERROR [checkout-api] Connection timeout to payment-gateway at line 45
```

Lines that match neither shape (blank lines, truncated JSON, free text,
binary garbage, etc.) are counted as parse failures and shown in the
dashboard instead of being dropped.

## Getting started

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Generate a sample log and try it

```bash
python generate_sample_logs.py sample_logs/app.log
python run.py
```

Then open `http://localhost:5000`, upload `sample_logs/app.log`, and click
**Analyze log**. You should see a few thousand lines processed, several
error clusters, and a visible spike in the time chart for the injected
payment-gateway incident.

You can also drive it from the command line:

```bash
curl -s -F "logfile=@sample_logs/app.log" http://localhost:5000/upload | python -m json.tool
```

## Running tests

```bash
pytest -v
```

The suite covers the JSON and plain-text parsers (valid and malformed
input), parse-failure counting, the signature normalization function
(same-signature vs. different-signature assertions), the clustering and
aggregation logic, the root-cause heuristic against every recognized
pattern, and the Flask upload endpoint.

## Project structure

```
app-log-correlator/
├── app/
│   ├── __init__.py         # Flask application factory
│   ├── parser.py           # dual-format log line parser (pure)
│   ├── signature.py        # message normalization + clustering (pure)
│   ├── rootcause.py        # root-cause heuristic hints (pure)
│   ├── routes.py           # Flask routes / upload endpoint
│   └── templates/
│       └── index.html      # dashboard UI (Tailwind + Chart.js via CDN)
├── tests/                  # pytest suite
├── generate_sample_logs.py # synthetic log generator
├── run.py                  # dev server entry point
├── requirements.txt
├── Dockerfile
└── .github/workflows/ci.yml
```

## Running with Docker

```bash
docker build -t app-log-correlator .
docker run -p 5000:5000 app-log-correlator
```

## Author

Hanaan Mir
