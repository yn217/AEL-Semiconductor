"""EXT-157 read-only subscription route status (issue #278). Pure logic; no network, no spawn.

Classifies a probe report (injected; fixtures in tests) into
unconnected / out-of-terms / available / blocked. Never reads or returns credentials,
never requires an API key, never falls back to a paid API.
"""
from __future__ import annotations
import re

STATES = ("available", "unconnected", "out-of-terms", "blocked")
PERMITTED_METHODS = ("local-bundle", "file-import", "clipboard-import", "cli")
_SECRET_KEYS = {"apiKey", "token", "cookie", "secret", "password", "sessionToken"}
_KEYS = {"routeId", "method", "authenticated", "contractActive", "usageAllowed", "paidApiFallback", "capabilities"}
_METHOD_CAPABILITIES = {method: frozenset(("local-bundle-export", "answer-import"))
                        for method in PERMITTED_METHODS}


def read_status(report):
    """Return {routeId, status, reasons, billing, sent}. Reasons are codes only."""
    reasons = []
    if not isinstance(report, dict):
        return _out(None, "blocked", ["report-invalid"])
    raw_route = report.get("routeId")
    route = raw_route if isinstance(raw_route, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", raw_route) else None
    if _SECRET_KEYS & set(report):
        reasons.append("credential-field-rejected")
    if set(report) - _KEYS - _SECRET_KEYS:
        reasons.append("unknown-field")
    if route is None:
        reasons.append("route-invalid")
    if report.get("method") not in PERMITTED_METHODS:
        reasons.append("no-permitted-method")
    if report.get("paidApiFallback") is True:
        reasons.append("paid-fallback-forbidden")
    elif "paidApiFallback" in report and type(report["paidApiFallback"]) is not bool:
        reasons.append("field-invalid:paidApiFallback")
    capabilities = report.get("capabilities")
    allowed = _METHOD_CAPABILITIES.get(report.get("method")) if isinstance(report.get("method"), str) else None
    if (not isinstance(capabilities, list) or not capabilities or
            not all(isinstance(c, str) and allowed and c in allowed for c in capabilities) or
            len(set(capabilities)) != len(capabilities)):
        reasons.append("capabilities-unconfirmed")
    if reasons:
        return _out(None, "blocked", reasons)
    for key in ("authenticated", "contractActive", "usageAllowed"):
        if not isinstance(report.get(key), bool):
            return _out(route, "blocked", ["field-invalid:" + key])
    if not report["authenticated"]:
        return _out(route, "unconnected", ["not-authenticated"])
    if not report["contractActive"]:
        return _out(route, "out-of-terms", ["contract-inactive"])
    if not report["usageAllowed"]:
        return _out(route, "out-of-terms", ["usage-limit-or-terms"])
    result = _out(route, "available", [])
    result["method"] = report["method"]
    result["capabilities"] = list(capabilities)
    result["capabilityBasis"] = "probe-report-unverified"
    return result


def _out(route, status, reasons):
    return {"routeId": route, "status": status, "reasons": reasons,
            "billing": "none", "sent": False, "capabilities": []}
