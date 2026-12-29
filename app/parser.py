"""Dual-format application log line parser.

Each input line is expected to be either:
  1. A structured JSON object, e.g.
     {"timestamp": "2024-01-15T10:23:01Z", "level": "ERROR",
      "service": "checkout-api", "message": "Connection timeout to
      payment-gateway", "stack": "..."}
  2. A common plain-text log line, e.g.
     2024-01-15T10:23:01Z ERROR [checkout-api] Connection timeout to
     payment-gateway at line 45

This module is pure (no I/O, no Flask) so it can be unit tested in
isolation. It never raises on bad input -- callers get back a
``ParsedLine`` describing success/failure so unparseable lines can be
counted rather than silently dropped.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

# Plain-text format:
#   <timestamp> <LEVEL> [<service>] <message>
# timestamp has no embedded whitespace (ISO-8601 style or similar).
PLAIN_TEXT_RE = re.compile(
    r"^\s*(?P<timestamp>\S+)\s+(?P<level>[A-Za-z]+)\s+\[(?P<service>[^\]]+)\]\s+(?P<message>.*\S)\s*$"
)

VALID_LEVELS = {
    "TRACE",
    "DEBUG",
    "INFO",
    "NOTICE",
    "WARN",
    "WARNING",
    "ERROR",
    "FATAL",
    "CRITICAL",
}

# Level names are normalized to a small canonical set for the dashboard
# breakdown while the original text is preserved on the entry.
LEVEL_ALIASES = {
    "WARNING": "WARN",
    "CRITICAL": "FATAL",
    "SEVERE": "ERROR",
}


@dataclass
class LogEntry:
    """A successfully parsed log line."""

    timestamp: Optional[datetime]
    timestamp_raw: str
    level: str
    service: str
    message: str
    stack: Optional[str] = None
    raw: str = ""
    format: str = "unknown"  # "json" or "plain"


@dataclass
class ParsedLine:
    """Result of attempting to parse a single raw line."""

    success: bool
    line_number: int
    raw: str
    entry: Optional[LogEntry] = None
    error: Optional[str] = None


def _normalize_level(level: str) -> str:
    level = (level or "").strip().upper()
    if not level:
        return "UNKNOWN"
    return LEVEL_ALIASES.get(level, level)


def parse_timestamp(value: object) -> Optional[datetime]:
    """Best-effort timestamp parsing. Returns None if unparseable.

    Results are always in UTC, because Python cannot compare timestamps with
    and without a timezone. A timestamp without one is assumed to be UTC.
    """
    parsed = _parse_any_timestamp(value)
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    try:
        return parsed.astimezone(timezone.utc)
    except OverflowError:
        return None


def _parse_any_timestamp(value: object) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (ValueError, OSError, OverflowError):
            return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    # Normalize a trailing 'Z' (UTC) to something fromisoformat accepts.
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        return datetime.fromisoformat(candidate)
    except ValueError:
        pass
    # A handful of other common formats seen in plain-text logs.
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S,%f",
        "%d/%b/%Y:%H:%M:%S %z",
        "%Y/%m/%d %H:%M:%S",
    ):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _parse_json_line(line: str) -> Optional[LogEntry]:
    try:
        data = json.loads(line)
    except (json.JSONDecodeError, ValueError):
        return None

    if not isinstance(data, dict):
        return None

    # A structured log record must carry at least a message of some kind;
    # otherwise we don't consider this a real log record even though it
    # happens to be valid JSON.
    message = data.get("message") or data.get("msg")
    if not message or not isinstance(message, str):
        return None

    timestamp_raw = data.get("timestamp") or data.get("time") or data.get("@timestamp") or ""
    ts = parse_timestamp(timestamp_raw)

    level = _normalize_level(str(data.get("level") or data.get("severity") or ""))
    service = str(data.get("service") or data.get("app") or data.get("component") or "unknown")
    stack = data.get("stack") or data.get("stacktrace") or data.get("exception")
    if stack is not None and not isinstance(stack, str):
        stack = str(stack)

    return LogEntry(
        timestamp=ts,
        timestamp_raw=str(timestamp_raw),
        level=level,
        service=service,
        message=message,
        stack=stack,
        raw=line,
        format="json",
    )


def _parse_plain_text_line(line: str) -> Optional[LogEntry]:
    match = PLAIN_TEXT_RE.match(line)
    if not match:
        return None

    groups = match.groupdict()
    level_token = groups["level"].upper()
    # Guard against accidentally matching arbitrary text as a level (e.g. a
    # sentence that happens to start with a capitalized word followed by a
    # bracketed token). Require the level to look like a real log level.
    if level_token not in VALID_LEVELS:
        return None

    timestamp_raw = groups["timestamp"]
    ts = parse_timestamp(timestamp_raw)

    return LogEntry(
        timestamp=ts,
        timestamp_raw=timestamp_raw,
        level=_normalize_level(level_token),
        service=groups["service"].strip(),
        message=groups["message"].strip(),
        stack=None,
        raw=line,
        format="plain",
    )


def parse_line(line: str, line_number: int = 0) -> ParsedLine:
    """Parse a single raw log line.

    Tries structured JSON first, then falls back to the plain-text
    regex format. Returns a ``ParsedLine`` marked unsuccessful (with an
    error message) if neither format matches, rather than raising.
    """
    stripped = line.rstrip("\n").rstrip("\r")

    if not stripped.strip():
        return ParsedLine(success=False, line_number=line_number, raw=stripped, error="blank line")

    entry = _parse_json_line(stripped)
    if entry is not None:
        return ParsedLine(success=True, line_number=line_number, raw=stripped, entry=entry)

    entry = _parse_plain_text_line(stripped)
    if entry is not None:
        return ParsedLine(success=True, line_number=line_number, raw=stripped, entry=entry)

    return ParsedLine(
        success=False,
        line_number=line_number,
        raw=stripped,
        error="line did not match JSON or plain-text log formats",
    )


def parse_log_text(text: str) -> list[ParsedLine]:
    """Parse a full multi-line log file's contents."""
    results = []
    for i, line in enumerate(text.splitlines(), start=1):
        results.append(parse_line(line, line_number=i))
    return results
