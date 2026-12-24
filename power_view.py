"""Core-side link derivation for the power exploration view; the viewer only renders these links."""


def navigation_links(register_result):
    """Bidirectional links: candidate -> referenced ids/obligations, and each referenced id -> candidates."""
    forward, backward = [], {}
    for cand in register_result["candidates"]:
        for ref in list(cand.get("refs", [])) + list(cand.get("obligationRefs", [])):
            forward.append(dict(source=cand["id"], target=ref))
            backward.setdefault(ref, []).append(cand["id"])
    return dict(forward=forward, backward=backward) if forward else {}
