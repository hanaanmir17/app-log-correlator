#!/usr/bin/env python3
"""Generate a realistic synthetic application log file for demoing the
App Log Correlator.

The generated file mixes:
  - multiple services
  - both supported line formats (JSON and plain-text)
  - several distinct, real-looking error signatures, each repeated many
    times with varying dynamic details (ids, uuids, numbers, paths)
  - a handful of genuinely unparseable garbage lines
  - an injected spike: one error signature suddenly repeats many times
    within a short time window, so the dashboard's time chart has an
    obvious, demoable spike

Usage:
    python generate_sample_logs.py [output_path] [--lines N] [--seed N]
"""
from __future__ import annotations

import argparse
import json
import random
import uuid
from datetime import datetime, timedelta

SERVICES = [
    "checkout-api",
    "inventory-service",
    "auth-service",
    "payment-gateway-client",
    "notification-worker",
]

# Each template is rendered with dynamic values so many "instances" map
# back to the same normalized signature.
ERROR_TEMPLATES = [
    {
        "service": "checkout-api",
        "level": "ERROR",
        "message": lambda: f"Connection timeout to payment-gateway after {random.choice([3000, 5000, 8000, 10000])}ms for order {uuid.uuid4()}",
        "stack": lambda: "TimeoutError: request timed out\n    at PaymentClient.charge (payment_client.py:{})".format(random.randint(30, 120)),
    },
    {
        "service": "inventory-service",
        "level": "ERROR",
        "message": lambda: f"Failed to reserve stock for sku-{random.randint(1000,9999)}: connection refused to warehouse-db at 10.0.{random.randint(0,255)}.{random.randint(0,255)}:5432",
        "stack": lambda: None,
    },
    {
        "service": "auth-service",
        "level": "ERROR",
        "message": lambda: f"Permission denied: user {uuid.uuid4()} is not authorized to access resource /accounts/{random.randint(10000,99999)}/settings",
        "stack": lambda: None,
    },
    {
        "service": "checkout-api",
        "level": "ERROR",
        "message": lambda: f"Cannot read properties of undefined (reading 'total') while computing cart {uuid.uuid4()} at {datetime.utcnow().isoformat()}Z",
        "stack": lambda: "TypeError: Cannot read properties of undefined (reading 'total')\n    at computeCartTotal (cart.js:{})".format(random.randint(10, 90)),
    },
    {
        "service": "notification-worker",
        "level": "ERROR",
        "message": lambda: f"Rate limit exceeded calling sms-provider for notification-{uuid.uuid4()}: 429 too many requests",
        "stack": lambda: None,
    },
    {
        "service": "payment-gateway-client",
        "level": "FATAL",
        "message": lambda: f"OutOfMemoryError while batching {random.randint(500,5000)} refund records in job batch-{random.randint(1,999)}",
        "stack": lambda: "java.lang.OutOfMemoryError: Java heap space\n    at RefundBatcher.process(RefundBatcher.java:{})".format(random.randint(50, 400)),
    },
    # This is the signature that will be spiked.
    {
        "service": "payment-gateway-client",
        "level": "ERROR",
        "message": lambda: f"Connection refused to payment-gateway upstream at 10.4.{random.randint(0,255)}.{random.randint(0,255)}:443 for transaction {uuid.uuid4()}",
        "stack": lambda: "ConnectionRefusedError: [Errno 111] Connection refused\n    at GatewayClient.send (gateway_client.py:{})".format(random.randint(20, 60)),
    },
]

WARN_MESSAGES = [
    lambda: f"Retrying request to inventory-service (attempt {random.randint(2,4)}) for sku-{random.randint(1000,9999)}",
    lambda: f"Slow query detected: {random.randint(800,3000)}ms for order lookup {uuid.uuid4()}",
    lambda: f"Cache miss for session {uuid.uuid4()}, falling back to database",
]

INFO_MESSAGES = [
    lambda: f"Order {uuid.uuid4()} placed successfully for customer {random.randint(10000,99999)}",
    lambda: f"Health check OK, uptime {random.randint(100,99999)}s",
    lambda: f"Processed batch of {random.randint(10,500)} notifications in {random.randint(50,900)}ms",
    lambda: f"User {uuid.uuid4()} logged in from 192.168.{random.randint(0,255)}.{random.randint(0,255)}",
]

DEBUG_MESSAGES = [
    lambda: f"Cache lookup for key order:{uuid.uuid4()} took {random.randint(1,20)}ms",
    lambda: f"Dispatching event OrderCreated for order {uuid.uuid4()}",
]

GARBAGE_LINES = [
    "###### CORRUPTED SEGMENT ######",
    "\x00\x01\x02 binary garbage not a log line",
    "----- end of transmission -----",
    "{not even close to json",
    "just some free text that is not a log line at all",
]


def render_json_line(ts: datetime, level: str, service: str, message: str, stack: str | None) -> str:
    record = {
        "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%S") + "Z",
        "level": level,
        "service": service,
        "message": message,
    }
    if stack:
        record["stack"] = stack
    return json.dumps(record)


def render_plain_line(ts: datetime, level: str, service: str, message: str) -> str:
    return f"{ts.strftime('%Y-%m-%dT%H:%M:%S')}Z {level} [{service}] {message}"


def render_entry(ts: datetime, level: str, service: str, message: str, stack: str | None) -> str:
    # Mix formats roughly 50/50; JSON is the only format that carries
    # stack traces in this generator (matches how real structured
    # loggers behave -- plain text loggers usually don't emit multi-line
    # stacks inline).
    if stack or random.random() < 0.5:
        return render_json_line(ts, level, service, message, stack)
    return render_plain_line(ts, level, service, message)


def generate(num_lines: int, seed: int) -> list[str]:
    random.seed(seed)
    start = datetime.utcnow() - timedelta(hours=3)
    lines: list[str] = []
    ts = start

    # Reserve room for the injected spike + garbage lines.
    spike_size = 180
    garbage_count = 12
    baseline_count = max(num_lines - spike_size - garbage_count, 200)

    # Baseline traffic: mostly INFO/DEBUG, some WARN, occasional ERROR
    # drawn from the templates above (excluding the one reserved for the
    # spike, which still appears occasionally at low volume).
    for _ in range(baseline_count):
        ts += timedelta(seconds=random.uniform(0.2, 4.0))
        roll = random.random()
        if roll < 0.55:
            level, service = "INFO", random.choice(SERVICES)
            message = random.choice(INFO_MESSAGES)()
            lines.append(render_entry(ts, level, service, message, None))
        elif roll < 0.75:
            level, service = "DEBUG", random.choice(SERVICES)
            message = random.choice(DEBUG_MESSAGES)()
            lines.append(render_entry(ts, level, service, message, None))
        elif roll < 0.90:
            level, service = "WARN", random.choice(SERVICES)
            message = random.choice(WARN_MESSAGES)()
            lines.append(render_entry(ts, level, service, message, None))
        else:
            template = random.choice(ERROR_TEMPLATES)
            message = template["message"]()
            stack = template["stack"]()
            lines.append(render_entry(ts, template["level"], template["service"], message, stack))

    # Inject the spike: the last ERROR_TEMPLATES entry (payment-gateway
    # connection-refused) suddenly fires many times within ~90 seconds,
    # simulating an upstream outage.
    spike_template = ERROR_TEMPLATES[-1]
    spike_start = ts + timedelta(minutes=5)
    spike_ts = spike_start
    for _ in range(spike_size):
        spike_ts += timedelta(seconds=random.uniform(0.1, 0.6))
        message = spike_template["message"]()
        stack = spike_template["stack"]()
        lines.append(
            render_entry(spike_ts, spike_template["level"], spike_template["service"], message, stack)
        )

    ts = spike_ts + timedelta(minutes=10)

    # A little more baseline traffic after the incident recovers.
    for _ in range(max(num_lines - len(lines) - garbage_count, 0)):
        ts += timedelta(seconds=random.uniform(0.2, 4.0))
        roll = random.random()
        if roll < 0.6:
            level, service = "INFO", random.choice(SERVICES)
            message = random.choice(INFO_MESSAGES)()
        elif roll < 0.85:
            level, service = "WARN", random.choice(SERVICES)
            message = random.choice(WARN_MESSAGES)()
        else:
            template = random.choice(ERROR_TEMPLATES)
            message = template["message"]()
            lines.append(render_entry(ts, template["level"], template["service"], message, template["stack"]()))
            continue
        lines.append(render_entry(ts, level, service, message, None))

    # Sprinkle in genuinely unparseable garbage lines throughout.
    for _ in range(garbage_count):
        pos = random.randint(0, len(lines) - 1)
        lines.insert(pos, random.choice(GARBAGE_LINES))

    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output",
        nargs="?",
        default="sample_logs/app.log",
        help="output file path (default: sample_logs/app.log)",
    )
    parser.add_argument("--lines", type=int, default=1500, help="approximate number of lines to generate")
    parser.add_argument("--seed", type=int, default=42, help="random seed for reproducibility")
    args = parser.parse_args()

    lines = generate(args.lines, args.seed)

    import os

    out_dir = os.path.dirname(args.output)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    with open(args.output, "w") as f:
        f.write("\n".join(lines) + "\n")

    print(f"Wrote {len(lines)} lines to {args.output}")


if __name__ == "__main__":
    main()
