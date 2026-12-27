"""EXT-125 integration candidate over existing direct IP boundary checks."""
import interface_contract
from candidates.ip_cross_consistency import compare_pair


def review_integration(binding, endpoints):
    base = compare_pair(binding, endpoints)
    if not base["findings"]:
        return dict(base, scope="direct_integration_candidate")
    pair = [next(e for e in endpoints if e["id"] == binding[side + "Ref"])
            for side in ("producer", "consumer")]
    checks = interface_contract.evaluate_binding(binding, pair)["findings"]
    findings = [f for f in checks if f["check"] in ("direction", "width", "domain", "reset", "dependency")]
    status = ("mismatch" if any(f["status"] == "mismatch" for f in findings) else
              "unknown" if any(f["status"] == "unknown" for f in findings) else "ok")
    return dict(base, status=status, findings=findings, scope="direct_integration_candidate",
                approved=False)
