"""Connection list for the interface-contract viewer, derived from hierarchy.children().

Only structural RTL facts are reported. Spec/SVA sides, direction and
compatibility are "unknown" because no reviewed contract data is supplied.
"""
from collections import OrderedDict

from hierarchy import signal_parts


def _endpoint(edge, port):
    return {"instance": edge["instance"], "module": edge["module"], "port": port["name"],
            "expression": port.get("expression"), "artifactId": edge.get("artifactId"),
            "resolution": edge.get("resolution")}


def connections(hierarchy_page):
    """Group named instance port connections by the local net slice they share.

    Order follows the instantiation order of the parent module so the
    original hierarchy placement is preserved. Instances of the same module
    stay distinct because endpoints are keyed by instance name.
    """
    if hierarchy_page.get("status") != "available":
        return {"status": hierarchy_page.get("status", "unknown"), "items": [], "total": 0}
    nets = OrderedDict()
    skipped = []
    for order, edge in enumerate(hierarchy_page["items"]):
        if edge["connectionMode"] != "named":
            skipped.append({"instance": edge["instance"], "reason": "unsupported connection form"})
            continue
        if edge["connectionCount"] > len(edge["connections"]):
            skipped.append({"instance": edge["instance"], "reason": "connection list truncated"})
        for port in edge["connections"]:
            parts = signal_parts(port.get("expression"))
            if not parts:
                continue
            for (name, low, high), _ in parts:
                nets.setdefault((name, low, high), []).append(
                    {**_endpoint(edge, port), "order": order})
    items = []
    for (name, low, high), endpoints in nets.items():
        if len({e["instance"] for e in endpoints}) < 2:
            continue
        slice_text = name if low is None else f"{name}[{high}:{low}]"
        items.append({
            "id": f"{hierarchy_page['module']}:{slice_text}",
            "net": name, "slice": None if low is None else [low, high],
            "endpoints": endpoints,
            "sides": {"rtl": "available", "spec": "unknown", "sva": "unknown"},
            "direction": "unknown", "compatibility": "unknown",
            "reason": "no reviewed producer/consumer contract",
        })
    covered = hierarchy_page["total"] <= hierarchy_page.get("start", 0) + len(hierarchy_page["items"])
    return {"status": "available", "module": hierarchy_page["module"],
            "artifactId": hierarchy_page.get("artifactId"),
            "items": items, "total": len(items), "skipped": skipped,
            "complete": covered and not skipped}
