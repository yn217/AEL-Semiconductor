"""Fake plugin fixture for EXT-150-C: returns a candidate-shaped result (or a deliberately bad one)."""
import json
import sys


def main():
    req = json.loads(sys.stdin.readline())
    mode = (req.get("params") or {}).get("mode", "ok")
    result = {"pluginId": "ael.fixture.fake", "pluginVersion": "1.0.0", "snapshotId": "SNAPSHOT-FIXTURE-1",
              "capability": req.get("method"),
              "results": [{"resultId": "R-1", "ruleId": "FAKE-001", "severity": "warning", "message": "fixture finding",
                           "references": [{"type": "rtl", "entityId": "SIG-1"}]}]}
    if mode == "wrong_version":
        result["pluginVersion"] = "9.9.9"
    elif mode == "wrong_snapshot":
        result["snapshotId"] = "SNAPSHOT-OTHER"
    elif mode == "bad_severity":
        result["results"][0]["severity"] = "fatal"
    elif mode == "direct_write":
        result["approvedLinks"] = [{"a": 1}]
    elif mode == "other_capability":
        result["capability"] = "rtl.write"
    elif mode == "lone_surrogate":
        result["results"][0]["message"] = "\ud800"
    elif mode == "missing_reference":
        result["results"][0]["references"] = [{"type": "rtl", "entityId": "SIG-9"}]
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": result}) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
