"""EXT-106 candidate for direct, explicitly scoped IP endpoint pairs.

Test-only adapter to the existing docs/39 interface checks. This does not
approve contracts or claim temporal, adapter or whole-system compatibility.
"""
from . import interface_contract


def _compare_pair(binding, endpoints):
    """Compare direct width, direction and reset assumptions with source text."""
    sources = {}

    def unknown(reason):
        return dict(status="unknown", reason=reason, findings=[], sources=sources,
                    scope="direct_structural_fields")

    pair = []
    for side in ("producer", "consumer"):
        ref = binding.get(side + "Ref")
        matches = [e for e in endpoints if ref and e.get("id") == ref]
        if len(matches) != 1:
            sources[side] = None
            pair.append(None)
        else:
            endpoint = matches[0]
            sources[side] = {k: endpoint[k] for k in ("id", "instanceRef", "sourceAnchors", "sourceText")
                             if k in endpoint}
            pair.append(endpoint)
    if any(e is None for e in pair):
        return unknown("endpoint_unresolved_or_ambiguous")
    if binding.get("adapterRef"):
        return unknown("adapter_contract_not_supported")
    if not all(e.get("instanceRef") for e in pair) or pair[0]["instanceRef"] == pair[1]["instanceRef"]:
        return unknown("distinct_instances_unconfirmed")
    for key in ("snapshot", "profile"):
        value = binding.get(key)
        if not value or any(e.get(key) != value for e in pair):
            return unknown("scope_unconfirmed_or_differs")
    if not all(e.get("sourceAnchors") and isinstance(e.get("sourceText"), str) and e["sourceText"].strip()
               for e in pair):
        return unknown("source_unconfirmed")

    result = interface_contract.evaluate_binding(binding, pair)
    findings = [f for f in result["findings"] if f["check"] in ("direction", "width", "reset")]
    status = ("mismatch" if any(f["status"] == "mismatch" for f in findings) else
              "unknown" if any(f["status"] == "unknown" for f in findings) else "ok")
    return dict(status=status, findings=findings, sources=sources, scope="direct_structural_fields")


CHECKS = ("direction", "width", "domain", "reset", "dependency")


def review_integration(binding, endpoints, dependencies=()):
    base = _compare_pair(binding, endpoints)
    if not base["findings"]:
        return dict(base, scope="direct_integration_candidate", approved=False, integrationVerified=False,
                    checksComplete=False)
    pair = [next(e for e in endpoints if e["id"] == binding[side + "Ref"])
            for side in ("producer", "consumer")]
    checks = interface_contract.evaluate_binding(binding, pair)["findings"]
    findings = [f for f in checks if f["check"] in CHECKS]
    complete = all(sum(f["check"] == check for f in findings) == 1 for check in CHECKS)
    # A resolvedRefs declaration alone cannot establish the referenced contract.
    for endpoint in pair:
        refs = endpoint.get("dependencyRefs")
        if not isinstance(refs, list) or not all(isinstance(r, str) and r for r in refs):
            continue
        unresolved = []
        for ref in refs:
            matches = [d for d in dependencies if isinstance(d, dict) and d.get("id") == ref]
            if (len(matches) != 1 or not matches[0].get("sourceAnchors")
                    or not matches[0].get("revision")
                    or any(matches[0].get(k) != binding.get(k) for k in ("snapshot", "profile"))):
                unresolved.append(ref)
        if unresolved:
            findings = [f for f in findings if f["check"] != "dependency"]
            findings.append(dict(check="dependency", status="unknown", reason="dependency_contract_unconfirmed",
                                 unresolved=sorted(set(unresolved)), endpointRef=endpoint["id"]))
            break
    # Contradictory reset metadata cannot establish a reset match even if both endpoints repeat it.
    for endpoint in pair:
        polarity = {"active_low": True, "active_high": False}.get(endpoint.get("resetPolarity"))
        active_low = endpoint.get("resetActiveLow")
        if polarity is not None and type(active_low) is bool and polarity != active_low:
            findings = [f for f in findings if f["check"] != "reset"]
            findings.append(dict(check="reset", status="unknown", reason="reset_metadata_conflict",
                                 endpointRef=endpoint["id"]))
            complete = False
            break
    for finding in findings:
        finding["sourceAnchors"] = {side: list(endpoint.get("sourceAnchors", []))
                                   for side, endpoint in zip(("producer", "consumer"), pair)}
    status = ("mismatch" if any(f["status"] == "mismatch" for f in findings) else
              "unknown" if not complete or any(f["status"] == "unknown" for f in findings) else "ok")
    return dict(base, status=status, findings=findings, scope="direct_integration_candidate",
                approved=False, integrationVerified=False, checksComplete=complete)
