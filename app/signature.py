"""Error signature normalization and clustering.

The goal is to take many raw error messages that are really "the same
underlying problem" with different dynamic details (a different order
id, a different UUID, a different timestamp, a different byte count)
and collapse them into one cluster with an occurrence count and a
first/last-seen window.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Optional

from app.parser import LogEntry

# Order matters: more specific patterns must run before more general ones
# (e.g. a UUID must be swallowed before the plain-number pattern would
# start chewing on its digit groups).

_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_ISO_TIMESTAMP_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b"
)
_IP_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_PATH_RE = re.compile(r"(?:/[A-Za-z0-9_\-.]+){2,}")
_HEX_ID_RE = re.compile(r"\b0x[0-9a-fA-F]+\b|\b[0-9a-fA-F]{12,}\b")
_EMAIL_RE = re.compile(r"\b[\w.\-]+@[\w.\-]+\.\w+\b")
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_QUOTED_RE = re.compile(r"'[^']*'|\"[^\"]*\"")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_message(message: str) -> str:
    """Strip dynamic/variable content out of a message so that repeated
    occurrences of the same underlying error collapse to identical text.
    """
    if not message:
        return ""

    text = message
    text = _UUID_RE.sub("<UUID>", text)
    text = _ISO_TIMESTAMP_RE.sub("<TIMESTAMP>", text)
    text = _EMAIL_RE.sub("<EMAIL>", text)
    text = _IP_RE.sub("<IP>", text)
    text = _PATH_RE.sub("<PATH>", text)
    text = _QUOTED_RE.sub("<VALUE>", text)
    text = _HEX_ID_RE.sub("<ID>", text)
    text = _NUMBER_RE.sub("<NUM>", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text


def _first_stack_frame(stack: Optional[str]) -> str:
    """Reduce a stack trace to its first line (the exception header) so
    that the exact call-site line numbers deeper in the trace don't
    fragment the cluster.
    """
    if not stack:
        return ""
    first_line = stack.strip().splitlines()[0]
    return normalize_message(first_line)


def compute_signature(message: str, stack: Optional[str] = None) -> str:
    """Compute a normalized "error signature" for a message (optionally
    combined with a stack trace's first line for extra specificity).
    """
    normalized = normalize_message(message)
    frame = _first_stack_frame(stack)
    if frame and frame != normalized:
        return f"{normalized} | {frame}"
    return normalized


@dataclass
class ClusterInstance:
    message: str
    raw: str
    timestamp: Optional[datetime]
    timestamp_raw: str


@dataclass
class Cluster:
    signature: str
    service: str
    level: str
    count: int = 0
    first_seen: Optional[datetime] = None
    last_seen: Optional[datetime] = None
    example_message: str = ""
    example_raw: str = ""
    instances: list = field(default_factory=list)

    def to_dict(self, max_instances: int = 200) -> dict:
        return {
            "signature": self.signature,
            "service": self.service,
            "level": self.level,
            "count": self.count,
            "first_seen": self.first_seen.isoformat() if self.first_seen else None,
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "example_message": self.example_message,
            "example_raw": self.example_raw,
            "instances": [
                {
                    "message": i.message,
                    "raw": i.raw,
                    "timestamp": i.timestamp.isoformat() if i.timestamp else None,
                    "timestamp_raw": i.timestamp_raw,
                }
                for i in self.instances[:max_instances]
            ],
        }


def cluster_entries(entries: Iterable[LogEntry]) -> list[Cluster]:
    """Group log entries into clusters keyed by (service, level,
    normalized signature). Returns clusters sorted by occurrence count,
    descending.
    """
    clusters: dict[tuple, Cluster] = {}

    for entry in entries:
        sig = compute_signature(entry.message, entry.stack)
        key = (entry.service, entry.level, sig)

        cluster = clusters.get(key)
        if cluster is None:
            cluster = Cluster(
                signature=sig,
                service=entry.service,
                level=entry.level,
                example_message=entry.message,
                example_raw=entry.raw,
            )
            clusters[key] = cluster

        cluster.count += 1
        cluster.instances.append(
            ClusterInstance(
                message=entry.message,
                raw=entry.raw,
                timestamp=entry.timestamp,
                timestamp_raw=entry.timestamp_raw,
            )
        )

        if entry.timestamp is not None:
            if cluster.first_seen is None or entry.timestamp < cluster.first_seen:
                cluster.first_seen = entry.timestamp
            if cluster.last_seen is None or entry.timestamp > cluster.last_seen:
                cluster.last_seen = entry.timestamp

    return sorted(clusters.values(), key=lambda c: c.count, reverse=True)
