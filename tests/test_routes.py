import io
import json

import pytest

from app import create_app


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


SAMPLE_LOG_LINES = [
    json.dumps(
        {
            "timestamp": "2024-01-15T10:00:00Z",
            "level": "ERROR",
            "service": "checkout-api",
            "message": "Connection timeout to payment-gateway after 3000ms",
        }
    ),
    json.dumps(
        {
            "timestamp": "2024-01-15T10:00:05Z",
            "level": "ERROR",
            "service": "checkout-api",
            "message": "Connection timeout to payment-gateway after 8000ms",
        }
    ),
    "2024-01-15T10:00:10Z INFO [checkout-api] Order placed successfully",
    "",
    "not a real log line at all",
]


class TestIndexRoute:
    def test_index_returns_200(self, client):
        resp = client.get("/")
        assert resp.status_code == 200
        assert b"App Log Correlator" in resp.data


class TestUploadRoute:
    def test_upload_no_file_returns_400(self, client):
        resp = client.post("/upload", data={})
        assert resp.status_code == 400

    def test_upload_valid_file_returns_dashboard(self, client):
        data = {
            "logfile": (io.BytesIO("\n".join(SAMPLE_LOG_LINES).encode("utf-8")), "test.log"),
        }
        resp = client.post("/upload", data=data, content_type="multipart/form-data")
        assert resp.status_code == 200
        payload = resp.get_json()
        assert payload["total_lines"] == 5
        assert payload["parsed_count"] == 3
        assert payload["parse_failures"] == 2
        assert payload["cluster_count"] == 2
        top = payload["clusters"][0]
        assert top["count"] == 2
        assert "root_cause_hint" in top

    def test_upload_reports_timeseries_for_top_clusters(self, client):
        lines = [
            json.dumps(
                {
                    "timestamp": f"2024-01-15T10:00:{i:02d}Z",
                    "level": "ERROR",
                    "service": "payment-gateway-client",
                    "message": f"Connection refused to gateway for txn-{i}",
                }
            )
            for i in range(10)
        ]
        data = {"logfile": (io.BytesIO("\n".join(lines).encode("utf-8")), "spike.log")}
        resp = client.post("/upload", data=data, content_type="multipart/form-data")
        payload = resp.get_json()
        assert payload["cluster_count"] == 1
        assert payload["clusters"][0]["count"] == 10
        assert len(payload["timeseries"]["labels"]) > 0
        assert payload["timeseries"]["series"][0]["label"].startswith("payment-gateway-client")


def test_timestamps_with_and_without_a_timezone_can_be_mixed(client):
    lines = [
        '{"timestamp": "2024-01-15T10:00:00Z", "level": "ERROR", "service": "api", "message": "boom"}',
        "2024-01-15T10:00:05 ERROR [api] boom",
        '{"timestamp": 1705312810, "level": "ERROR", "service": "api", "message": "boom"}',
        "2024-01-15T15:30:15+05:30 ERROR [api] boom",
    ]
    res = client.post(
        "/upload",
        data={"logfile": (io.BytesIO("\n".join(lines).encode()), "mixed.log")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    cluster = res.get_json()["clusters"][0]
    assert cluster["count"] == 4
    assert cluster["first_seen"] == "2024-01-15T10:00:00+00:00"
    assert cluster["last_seen"] == "2024-01-15T10:00:15+00:00"


@pytest.mark.parametrize(
    "message, limited",
    [("Upstream returned 429", True), ("HTTP status: 429", True), ("Order 429 failed", False)],
)
def test_status_429_gets_the_rate_limit_hint(client, message, limited):
    line = f"2024-01-15T10:00:05 ERROR [api] {message}"
    res = client.post(
        "/upload",
        data={"logfile": (io.BytesIO(line.encode()), "app.log")},
        content_type="multipart/form-data",
    )
    hint = res.get_json()["clusters"][0]["root_cause_hint"]
    assert ("rate limit" in hint) is limited
