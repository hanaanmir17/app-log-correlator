from app.rootcause import hint_for_message, rule_name_for_message


class TestRootCauseHints:
    def test_timeout_pattern_detected(self):
        hint = hint_for_message("Connection timeout to payment-gateway after <NUM>ms")
        assert hint
        assert "timeout" in hint.lower()

    def test_timed_out_variant_detected(self):
        assert rule_name_for_message("request timed out waiting for response") == "timeout"

    def test_connection_refused_pattern_detected(self):
        hint = hint_for_message("Failed to reserve stock: connection refused to warehouse-db")
        assert hint
        assert rule_name_for_message("connection refused to warehouse-db") == "connection_refused"

    def test_null_reference_pattern_detected(self):
        assert rule_name_for_message("Cannot read properties of undefined (reading 'total')") == "null_reference"

    def test_null_pointer_exception_variant_detected(self):
        assert rule_name_for_message("java.lang.NullPointerException at Foo.bar") == "null_reference"

    def test_permission_denied_pattern_detected(self):
        assert rule_name_for_message("Permission denied: user not authorized to access resource") == "permission_denied"

    def test_forbidden_variant_detected(self):
        assert rule_name_for_message("403 forbidden accessing /admin") == "permission_denied"

    def test_out_of_memory_pattern_detected(self):
        assert rule_name_for_message("OutOfMemoryError while batching <NUM> refund records") == "out_of_memory"

    def test_heap_space_variant_detected(self):
        assert rule_name_for_message("java.lang.OutOfMemoryError: Java heap space") == "out_of_memory"

    def test_rate_limit_pattern_detected(self):
        assert rule_name_for_message("Rate limit exceeded calling sms-provider: 429 too many requests") == "rate_limit"

    def test_throttled_variant_detected(self):
        assert rule_name_for_message("request was throttled by upstream service") == "rate_limit"

    def test_no_match_returns_empty_hint(self):
        hint = hint_for_message("Order <UUID> placed successfully for customer <NUM>")
        assert hint == ""
        assert rule_name_for_message("Order <UUID> placed successfully for customer <NUM>") == ""

    def test_empty_message_returns_empty_hint(self):
        assert hint_for_message("") == ""

    def test_hint_is_plain_language_string(self):
        hint = hint_for_message("connection refused")
        assert isinstance(hint, str)
        assert len(hint) > 10
