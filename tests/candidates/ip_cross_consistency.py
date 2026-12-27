"""EXT-106 candidate for direct, explicitly scoped IP endpoint pairs.

Test-only adapter to the existing docs/39 interface checks. This does not
approve contracts or claim temporal, adapter or whole-system compatibility.
"""
import interface_contract


def compare_pair(binding, endpoints):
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
