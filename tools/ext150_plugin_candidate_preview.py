"""EXT-150-C fixed host-response fixture, without starting a plugin."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sael.core.plugin_candidate import Rejected, validate


def run_fixture():
    registration = {"pluginId": "ael.analyzer.cdc", "version": "1.0.0",
                    "capabilities": ["cdc.detect"]}
    target = {"snapshotId": "SNAPSHOT-00231"}
    index = {"rtl": {"SIG-1"}}
    response = {"pluginId": "ael.analyzer.cdc", "pluginVersion": "1.0.0",
                "snapshotId": "SNAPSHOT-00231", "capability": "cdc.detect",
                "results": [{"resultId": "R-1", "ruleId": "CDC-001",
                             "severity": "error", "message": "Clock crossing",
                             "references": [{"type": "rtl", "entityId": "SIG-1"}]}]}
    cases = {
        "valid": json.dumps(response),
        "invalid-type": json.dumps(dict(response, results={})),
        "old-version": json.dumps(dict(response, pluginVersion="0.9.0")),
        "old-snapshot": json.dumps(dict(response, snapshotId="old")),
        "undeclared": json.dumps(dict(response, capability="rtl.write")),
        "duplicate-key": '{"pluginId":"a","pluginId":"b"}',
        "direct-write": json.dumps(dict(response, evidenceRun={})),
    }
    outcomes = {}
    for name, raw in cases.items():
        try:
            outcomes[name] = {"candidate": validate(raw, registration, target, "cdc.detect", index)}
        except Rejected as error:
            outcomes[name] = {"rejected": error.code, "pointer": error.pointer}
    return outcomes


if __name__ == "__main__":
    print(json.dumps(run_fixture(), ensure_ascii=False, indent=2))
