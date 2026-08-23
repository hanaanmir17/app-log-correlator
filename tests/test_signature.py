from datetime import datetime

from app.parser import LogEntry
from app.signature import cluster_entries, compute_signature, normalize_message


class TestNormalizeMessage:
    def test_numbers_are_stripped_to_same_signature(self):
        a = normalize_message("Connection timeout to payment-gateway after 3000ms")
        b = normalize_message("Connection timeout to payment-gateway after 8000ms")
        assert a == b

    def test_uuids_are_stripped_to_same_signature(self):
        a = normalize_message("Failed to reserve stock for order 5f8d3c2a-1234-4abc-9def-abcdef123456")
        b = normalize_message("Failed to reserve stock for order 11111111-2222-4333-8444-555555555555")
        assert a == b

    def test_timestamps_are_stripped_to_same_signature(self):
        a = normalize_message("Retry scheduled at 2024-01-15T10:23:01Z for job")
        b = normalize_message("Retry scheduled at 2024-02-20T03:11:59Z for job")
        assert a == b

    def test_ids_and_paths_are_stripped_to_same_signature(self):
        a = normalize_message("Cannot access /accounts/12345/settings/profile")
        b = normalize_message("Cannot access /accounts/98765/settings/profile")
        assert a == b

    def test_combined_dynamic_fields_normalize_identically(self):
        a = normalize_message(
            "Connection refused to payment-gateway upstream at 10.4.55.2:443 for transaction "
            "a1b2c3d4-e5f6-4789-a012-b3c4d5e6f789"
        )
        b = normalize_message(
            "Connection refused to payment-gateway upstream at 10.4.90.7:443 for transaction "
            "9f8e7d6c-5b4a-4321-9876-543210fedcba"
        )
        assert a == b

    def test_genuinely_different_errors_normalize_differently(self):
        a = normalize_message("Connection timeout to payment-gateway after 3000ms")
        b = normalize_message("Permission denied: user not authorized to access resource")
        assert a != b

    def test_different_error_types_with_similar_shape_still_differ(self):
        a = normalize_message("Failed to reserve stock for sku-1234: connection refused")
        b = normalize_message("Failed to reserve stock for sku-1234: out of memory")
        assert a != b

    def test_empty_message_normalizes_to_empty_string(self):
        assert normalize_message("") == ""


class TestComputeSignature:
    def test_signature_incorporates_stack_first_frame(self):
        sig_a = compute_signature(
            "Connection timeout", stack="TimeoutError: boom\n    at foo (a.py:10)"
        )
        sig_b = compute_signature(
            "Connection timeout", stack="TimeoutError: boom\n    at foo (a.py:99)"
        )
        # Line numbers differ but should normalize to the same signature.
        assert sig_a == sig_b

    def test_signature_without_stack_uses_message_only(self):
        sig = compute_signature("Connection timeout to payment-gateway after 3000ms")
        assert "<NUM>" in sig


def _entry(message, service="checkout-api", level="ERROR", ts=None, stack=None):
    return LogEntry(
        timestamp=ts,
        timestamp_raw=str(ts) if ts else "",
        level=level,
        service=service,
        message=message,
        stack=stack,
        raw=message,
        format="json",
    )


class TestClusterEntries:
    def test_repeated_signature_collapses_into_one_cluster(self):
        entries = [
            _entry("Connection timeout to payment-gateway after 3000ms"),
            _entry("Connection timeout to payment-gateway after 5000ms"),
            _entry("Connection timeout to payment-gateway after 9000ms"),
        ]
        clusters = cluster_entries(entries)
        assert len(clusters) == 1
        assert clusters[0].count == 3

    def test_different_signatures_produce_different_clusters(self):
        entries = [
            _entry("Connection timeout to payment-gateway after 3000ms"),
            _entry("Permission denied: user not authorized"),
        ]
        clusters = cluster_entries(entries)
        assert len(clusters) == 2

    def test_different_services_kept_separate_even_with_same_message_shape(self):
        entries = [
            _entry("Connection timeout after 3000ms", service="checkout-api"),
            _entry("Connection timeout after 5000ms", service="inventory-service"),
        ]
        clusters = cluster_entries(entries)
        assert len(clusters) == 2

    def test_clusters_sorted_by_count_descending(self):
        entries = (
            [_entry("Connection timeout after 3000ms")] * 5
            + [_entry("Permission denied: user not authorized")] * 2
        )
        clusters = cluster_entries(entries)
        assert clusters[0].count == 5
        assert clusters[1].count == 2

    def test_first_and_last_seen_computed_correctly(self):
        t1 = datetime(2024, 1, 15, 10, 0, 0)
        t2 = datetime(2024, 1, 15, 10, 5, 0)
        t3 = datetime(2024, 1, 15, 9, 55, 0)
        entries = [
            _entry("Connection timeout after 3000ms", ts=t1),
            _entry("Connection timeout after 5000ms", ts=t2),
            _entry("Connection timeout after 9000ms", ts=t3),
        ]
        clusters = cluster_entries(entries)
        assert clusters[0].first_seen == t3
        assert clusters[0].last_seen == t2

    def test_example_message_is_preserved_raw(self):
        entries = [_entry("Connection timeout to payment-gateway after 3000ms")]
        clusters = cluster_entries(entries)
        assert clusters[0].example_message == "Connection timeout to payment-gateway after 3000ms"

    def test_cluster_to_dict_contains_expected_keys(self):
        entries = [_entry("Connection timeout to payment-gateway after 3000ms")]
        clusters = cluster_entries(entries)
        d = clusters[0].to_dict()
        for key in ("signature", "service", "level", "count", "first_seen", "last_seen", "example_message", "instances"):
            assert key in d

    def test_empty_entries_produce_no_clusters(self):
        assert cluster_entries([]) == []
