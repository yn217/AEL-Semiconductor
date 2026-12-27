"""EXT-152 read-only import compatibility probe. Does not run EDA tools."""
from hashlib import sha256
import json

import eda_adapter
import eda_capability

_SCOPE = ("snapshotId", "profileId", "compileDigest", "conditionsDigest")


def inspect_artifact(raw, metadata):
    if not isinstance(raw, bytes) or len(raw) > 16 * 1024**2:
        raise ValueError("Unsupported artifact size")
    provenance = dict(metadata, sha256=sha256(raw).hexdigest())
    if metadata.get("sha256") != provenance["sha256"]:
        return dict(status="invalid", reason="artifact digest mismatch", provenance=provenance)
    kind = metadata.get("formatId")
    version = metadata.get("formatVersion")
    tool, tool_version = metadata.get("toolName"), metadata.get("toolVersion")
    capability = eda_capability.classify(tool, tool_version, kind, version)
    if capability["status"] == "unsupported":
        return dict(status="unsupported", capability=capability, provenance=provenance)
    try:
        if kind == "ael-eda-csv":
            records = eda_adapter.parse_csv(raw)
        elif kind == "sarif":
            report = json.loads(raw)
            if report.get("version") != version or len(report.get("runs", [])) != 1:
                raise ValueError("Expected one SARIF run of declared version")
            run = report["runs"][0]
            driver = run.get("tool", {}).get("driver", {})
            actual = driver.get("semanticVersion") or driver.get("version")
            if driver.get("name") != tool or actual != tool_version:
                raise ValueError("SARIF tool identity mismatch")
            if run.get("externalPropertyFileReferences") or not isinstance(run.get("results"), list):
                raise ValueError("External or missing SARIF results")
            records = run["results"]
        else:
            raise ValueError("Unsupported parser")
    except (ValueError, UnicodeError, TypeError, KeyError) as error:
        return dict(status="unsupported", reason=str(error), capability=capability, provenance=provenance)
    return dict(status="experimental", capability=capability, provenance=provenance,
                recordCount=len(records), records=records, analysisStatus="unverified")


def comparable(left, right):
    missing = [k for k in _SCOPE if not left.get(k) or not right.get(k)]
    if missing:
        return dict(status="unknown", reasons=missing)
    different = [k for k in _SCOPE if left[k] != right[k]]
    return dict(status="incomparable" if different else "scope_match", reasons=different)
