"""Heuristic root-cause hinting.

Given a normalized error message/signature, look for a handful of very
common failure patterns and attach a short, plain-language likely-cause
hint. When nothing recognizable matches, an empty hint is returned
rather than forcing a guess.
"""
from __future__ import annotations

import re
from typing import NamedTuple


class RootCauseRule(NamedTuple):
    name: str
    pattern: re.Pattern
    hint: str


RULES: list[RootCauseRule] = [
    RootCauseRule(
        "timeout",
        re.compile(r"\btime[\s_-]?out\b|\btimed out\b", re.IGNORECASE),
        "Likely a network or downstream-service timeout. Check the latency, "
        "health, and availability of the dependency being called.",
    ),
    RootCauseRule(
        "connection_refused",
        re.compile(
            r"connection refused|econnrefused|could not connect|connection reset",
            re.IGNORECASE,
        ),
        "The target host/port is likely down or unreachable. Verify the "
        "dependent service is running and that network/firewall rules "
        "allow the connection.",
    ),
    RootCauseRule(
        "null_reference",
        re.compile(
            r"nullpointerexception|null pointer|"
            r"cannot read propert(?:y|ies) of (?:null|undefined)|"
            r"undefined is not a function|"
            r"\bnonetype\b.*\battribute\b|"
            r"\bnull\b.*\breference\b",
            re.IGNORECASE,
        ),
        "Looks like a null/undefined reference. Likely a missing null-check "
        "or an unexpected empty response earlier in the code path.",
    ),
    RootCauseRule(
        "permission_denied",
        re.compile(
            r"permission denied|access denied|forbidden|unauthorized|eacces",
            re.IGNORECASE,
        ),
        "Looks like an authorization/permissions problem. Check credentials, "
        "IAM roles/policies, or file and API permissions.",
    ),
    RootCauseRule(
        "out_of_memory",
        re.compile(
            r"out of memory|outofmemoryerror|\boom\b|"
            r"memory limit exceeded|heap space",
            re.IGNORECASE,
        ),
        "Likely a memory exhaustion issue. Check for leaks, unbounded "
        "caches/collections, or raise the memory/heap limit.",
    ),
    RootCauseRule(
        "rate_limit",
        re.compile(
            r"rate limit|too many requests|throttl(?:e|ed|ing)"
            r"|\b(?:http|status|code|response|returned|got)\b\D{0,10}\b429\b",
            re.IGNORECASE,
        ),
        "Likely hitting an API or service rate limit. Consider backoff/"
        "retry logic or requesting a higher quota.",
    ),
]


def hint_for_message(normalized_message: str) -> str:
    """Return a plain-language likely-cause hint for a normalized error
    message, or an empty string if no known pattern matches.
    """
    if not normalized_message:
        return ""
    for rule in RULES:
        if rule.pattern.search(normalized_message):
            return rule.hint
    return ""


def rule_name_for_message(normalized_message: str) -> str:
    """Return the internal rule name that matched (mainly useful for
    tests/debugging), or an empty string if nothing matched.
    """
    if not normalized_message:
        return ""
    for rule in RULES:
        if rule.pattern.search(normalized_message):
            return rule.name
    return ""
