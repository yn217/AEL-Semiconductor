"""Read-only project-local candidate previews, outside the canonical sidecar."""
from hashlib import sha256
from functools import lru_cache
import json
from model_loader import safe_path
from decision_table import DecisionTablePreview


@lru_cache(maxsize=4)
def _compile_preview(raw):
    # Content-keyed, bounded cache. Evaluation never mutates the compiled table.
    table = json.loads(raw)
    preview = DecisionTablePreview(table)
    anchors = frozenset(a for rule in table["rules"] for value in rule["expectations"].values()
                        for a in value["sourceAnchorRefs"])
    return table, preview, anchors


def decision_page(model, start=0, size=50):
    path = safe_path(model.root, "analysis/decision-table-preview.json")
    with path.open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("Decision preview exceeds size limit")
    table, preview, ids = _compile_preview(raw)
    if table["profileId"] != model.profile:
        raise ValueError("Decision preview profile differs")
    page = preview.page(start, size)
    anchors = {}
    for key in ids:
        record = model.records.get(key)
        if not record or record["kind"] != "Anchor" or key not in model.resolved:
            continue
        anchors[key] = {"artifact": record["artifact"], "span": model.anchor_spans[key]}
    return dict(page, title=table["title"], snapshotId=model.snapshot_id,
                previewDigest=sha256(raw).hexdigest(), anchors=anchors,
                axes=[a["id"] for a in table["axes"]], outputs=[o["id"] for o in table["outputs"]])
