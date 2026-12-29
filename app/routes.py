"""Flask routes for App Log Correlator."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, render_template, request

from app.parser import parse_log_text
from app.rootcause import hint_for_message
from app.signature import cluster_entries

bp = Blueprint("main", __name__)

TOP_CLUSTERS_LIMIT = 15
TIMESERIES_TOP_N = 5
MAX_PREVIEW_BYTES = 32 * 1024 * 1024


@bp.route("/")
def index():
    return render_template("index.html")


def _bucket_timeseries(clusters, top_n=TIMESERIES_TOP_N):
    """Build an occurrences-over-time series for the top N clusters so
    spikes are visible. Buckets are chosen automatically based on the
    overall time span of the selected clusters' timestamped instances.
    """
    top = clusters[:top_n]

    timestamps = []
    for c in top:
        for inst in c.instances:
            if inst.timestamp is not None:
                timestamps.append(inst.timestamp)

    if not timestamps:
        return {"labels": [], "series": []}

    start = min(timestamps)
    end = max(timestamps)
    span_seconds = max((end - start).total_seconds(), 1)

    # Aim for roughly 30-60 buckets so a short-lived spike stands out
    # instead of being smeared across a single bucket.
    target_buckets = 40
    bucket_seconds = max(int(span_seconds / target_buckets), 1)

    bucket_count = int(span_seconds // bucket_seconds) + 2

    labels = []
    bucket_starts = []
    for i in range(bucket_count):
        b_start = start + timedelta(seconds=i * bucket_seconds)
        bucket_starts.append(b_start)
        labels.append(b_start.strftime("%H:%M:%S"))

    series = []
    for c in top:
        counts = [0] * bucket_count
        for inst in c.instances:
            if inst.timestamp is None:
                continue
            offset = (inst.timestamp - start).total_seconds()
            idx = int(offset // bucket_seconds)
            idx = max(0, min(idx, bucket_count - 1))
            counts[idx] += 1
        label = f"{c.service}: {c.signature[:60]}"
        series.append({"label": label, "data": counts})

    return {"labels": labels, "series": series}


def build_dashboard(text: str) -> dict:
    """Parse raw log text and build the full dashboard payload. Pure
    with respect to Flask (only depends on the parser/signature/
    rootcause modules), so it is easy to exercise in tests too.
    """
    parsed_lines = parse_log_text(text)

    total_lines = len(parsed_lines)
    entries = [pl.entry for pl in parsed_lines if pl.success]
    failures = [pl for pl in parsed_lines if not pl.success]

    level_breakdown = Counter(e.level for e in entries)

    clusters = cluster_entries(entries)

    cluster_payload = []
    for c in clusters[:TOP_CLUSTERS_LIMIT]:
        d = c.to_dict()
        # Signatures have their numbers removed, so a status code such as 429
        # can only be found in the original message.
        d["root_cause_hint"] = hint_for_message(c.signature) or hint_for_message(c.example_message)
        cluster_payload.append(d)

    timeseries = _bucket_timeseries(clusters, top_n=TIMESERIES_TOP_N)

    service_breakdown = Counter(e.service for e in entries)

    return {
        "total_lines": total_lines,
        "parsed_count": len(entries),
        "parse_failures": len(failures),
        "parse_failure_examples": [
            {"line_number": f.line_number, "raw": f.raw, "error": f.error}
            for f in failures[:25]
        ],
        "level_breakdown": dict(level_breakdown),
        "service_breakdown": dict(service_breakdown),
        "cluster_count": len(clusters),
        "clusters": cluster_payload,
        "timeseries": timeseries,
    }


@bp.route("/upload", methods=["POST"])
def upload():
    if "logfile" not in request.files:
        return jsonify({"error": "no file field named 'logfile' in request"}), 400

    file = request.files["logfile"]
    if file.filename == "":
        return jsonify({"error": "no file selected"}), 400

    raw_bytes = file.read()
    if len(raw_bytes) > MAX_PREVIEW_BYTES:
        return jsonify({"error": "file too large"}), 400

    try:
        text = raw_bytes.decode("utf-8", errors="replace")
    except Exception as exc:  # pragma: no cover - decode with replace basically never raises
        return jsonify({"error": f"could not decode file: {exc}"}), 400

    dashboard = build_dashboard(text)
    return jsonify(dashboard)
