import json
from datetime import datetime

from app.parser import parse_line, parse_log_text, parse_timestamp


class TestJsonParsing:
    def test_valid_json_line_parses(self):
        line = json.dumps(
            {
                "timestamp": "2024-01-15T10:23:01Z",
                "level": "ERROR",
                "service": "checkout-api",
                "message": "Connection timeout to payment-gateway",
            }
        )
        result = parse_line(line, 1)
        assert result.success is True
        assert result.entry.level == "ERROR"
        assert result.entry.service == "checkout-api"
        assert result.entry.message == "Connection timeout to payment-gateway"
        assert result.entry.format == "json"

    def test_valid_json_line_with_stack(self):
        line = json.dumps(
            {
                "timestamp": "2024-01-15T10:23:01Z",
                "level": "FATAL",
                "service": "payment-gateway-client",
                "message": "OutOfMemoryError while batching",
                "stack": "java.lang.OutOfMemoryError\n    at Foo.bar(Foo.java:10)",
            }
        )
        result = parse_line(line, 1)
        assert result.success is True
        assert result.entry.stack.startswith("java.lang.OutOfMemoryError")

    def test_json_level_alias_normalized(self):
        line = json.dumps({"timestamp": "2024-01-15T10:23:01Z", "level": "warning", "service": "x", "message": "m"})
        result = parse_line(line, 1)
        assert result.success is True
        assert result.entry.level == "WARN"

    def test_json_missing_service_defaults_unknown(self):
        line = json.dumps({"timestamp": "2024-01-15T10:23:01Z", "level": "INFO", "message": "no service given"})
        result = parse_line(line, 1)
        assert result.success is True
        assert result.entry.service == "unknown"

    def test_json_missing_message_is_not_a_log_record(self):
        # Valid JSON, but no message field -- not a usable log record, so
        # it should fail rather than be accepted with an empty message.
        line = json.dumps({"timestamp": "2024-01-15T10:23:01Z", "level": "ERROR", "service": "x"})
        result = parse_line(line, 1)
        assert result.success is False

    def test_malformed_json_falls_through_to_failure(self):
        line = '{"timestamp": "2024-01-15T10:23:01Z", "level": "ERROR", "message": "unterminated'
        result = parse_line(line, 1)
        assert result.success is False
        assert result.error is not None

    def test_json_array_is_not_a_log_record(self):
        line = json.dumps([1, 2, 3])
        result = parse_line(line, 1)
        assert result.success is False

    def test_json_timestamp_parsed_to_datetime(self):
        line = json.dumps(
            {"timestamp": "2024-01-15T10:23:01Z", "level": "ERROR", "service": "x", "message": "boom"}
        )
        result = parse_line(line, 1)
        assert isinstance(result.entry.timestamp, datetime)
        assert result.entry.timestamp.year == 2024


class TestPlainTextParsing:
    def test_valid_plain_text_line_parses(self):
        line = "2024-01-15T10:23:01Z ERROR [checkout-api] Connection timeout to payment-gateway at line 45"
        result = parse_line(line, 1)
        assert result.success is True
        assert result.entry.level == "ERROR"
        assert result.entry.service == "checkout-api"
        assert result.entry.message == "Connection timeout to payment-gateway at line 45"
        assert result.entry.format == "plain"

    def test_plain_text_level_alias_normalized(self):
        line = "2024-01-15T10:23:01Z WARNING [auth-service] token refresh slow"
        result = parse_line(line, 1)
        assert result.success is True
        assert result.entry.level == "WARN"

    def test_plain_text_invalid_level_token_fails(self):
        # "Something" is not a real log level, so this should not match
        # the plain-text format at all.
        line = "2024-01-15T10:23:01Z Something [checkout-api] not really a log level"
        result = parse_line(line, 1)
        assert result.success is False

    def test_plain_text_missing_brackets_fails(self):
        line = "2024-01-15T10:23:01Z ERROR checkout-api Connection timeout"
        result = parse_line(line, 1)
        assert result.success is False

    def test_plain_text_missing_message_fails(self):
        line = "2024-01-15T10:23:01Z ERROR [checkout-api]"
        result = parse_line(line, 1)
        assert result.success is False


class TestUnparseableLines:
    def test_blank_line_counts_as_failure(self):
        result = parse_line("", 1)
        assert result.success is False
        assert result.error == "blank line"

    def test_whitespace_only_line_counts_as_failure(self):
        result = parse_line("   \t  ", 1)
        assert result.success is False

    def test_garbage_line_counts_as_failure(self):
        result = parse_line("###### CORRUPTED SEGMENT ######", 1)
        assert result.success is False

    def test_free_text_line_counts_as_failure(self):
        result = parse_line("just some free text that is not a log line at all", 1)
        assert result.success is False

    def test_parse_log_text_counts_failures_and_successes(self):
        text = "\n".join(
            [
                json.dumps({"timestamp": "2024-01-15T10:23:01Z", "level": "ERROR", "service": "x", "message": "boom"}),
                "2024-01-15T10:23:02Z INFO [x] all good",
                "not a log line at all",
                "",
                "{broken json",
            ]
        )
        results = parse_log_text(text)
        assert len(results) == 5
        successes = [r for r in results if r.success]
        failures = [r for r in results if not r.success]
        assert len(successes) == 2
        assert len(failures) == 3

    def test_line_numbers_are_assigned_correctly(self):
        text = "not a log line\n2024-01-15T10:23:02Z INFO [x] ok"
        results = parse_log_text(text)
        assert results[0].line_number == 1
        assert results[1].line_number == 2


class TestTimestampParsing:
    def test_parses_iso_with_z_suffix(self):
        ts = parse_timestamp("2024-01-15T10:23:01Z")
        assert ts is not None
        assert ts.year == 2024 and ts.month == 1 and ts.day == 15

    def test_parses_iso_with_offset(self):
        ts = parse_timestamp("2024-01-15T10:23:01+00:00")
        assert ts is not None

    def test_parses_epoch_seconds(self):
        ts = parse_timestamp(1705315381)
        assert ts is not None

    def test_unparseable_timestamp_returns_none(self):
        assert parse_timestamp("not-a-timestamp") is None

    def test_none_timestamp_returns_none(self):
        assert parse_timestamp(None) is None
