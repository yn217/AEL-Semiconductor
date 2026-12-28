"""Read-only comparison of current patterns and explicitly supplied signatures."""
from hashlib import sha256
import json

from sael.source.model_loader import safe_path
from sael.verification import verification_equivalence as equivalence


def _digest(record):
    data = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(data.encode("utf-8")).hexdigest()


def _signatures(model):
    path = safe_path(model.root, ".sael-workbench/verification-signatures.json")
    if not path.is_file():
        return {}, "署名候補は未登録です。"
    if path.stat().st_size > 4 * 1024 * 1024:
        return {}, "署名候補ファイルが大きすぎます。"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("snapshotId") != model.snapshot_id or data.get("profileId") != model.profile:
            return {}, "署名候補の版またはプロファイルが一致しません。"
        return data.get("signatures", {}), None
    except (ValueError, OSError, AttributeError):
        return {}, "署名候補ファイルを読み取れません。"


def page(model, *, left=None, right=None, search="", offset=0, limit=100):
    if type(offset) is not int or offset < 0 or not 1 <= limit <= 100:
        raise ValueError("Invalid comparison window")
    patterns = {p["id"]: p for p in model.by_kind.get("VerificationPattern", [])
                if model.profile in p.get("profiles", []) and p.get("lifecycle") != "deprecated"}
    ids = sorted(p for p in patterns if search.casefold() in
                 (p + " " + patterns[p].get("title", "")).casefold())
    out = dict(patterns=[dict(id=p, title=patterns[p].get("title", "")) for p in ids[offset:offset + limit]],
               total=len(ids), nextOffset=offset + limit if offset + limit < len(ids) else None)
    if not left and not right:
        return out
    if not left or not right or left == right or left not in patterns or right not in patterns:
        raise ValueError("Two distinct current-profile patterns are required")
    signatures, diagnostic = _signatures(model)
    sides, usable = {}, {}
    for side, pid in (("left", left), ("right", right)):
        record = patterns[pid]
        digest = _digest(record)
        anchors = sorted({a for req in record.get("requirements", [])
                          for a in model.records.get(req, {}).get("sourceAnchors", [])
                          if model.records.get(a, {}).get("kind") == "Anchor"})
        sides[side] = dict(id=pid, record=record, recordDigest=digest, anchors=anchors)
        entry = signatures.get(pid) if isinstance(signatures, dict) else None
        if not isinstance(entry, dict) or entry.get("recordDigest") != digest:
            continue
        signature = entry.get("signature")
        if not isinstance(signature, dict) or signature.get("profileId") != model.profile:
            continue
        if signature.get("id", pid) != pid:
            continue
        signature = dict(signature, id=pid)
        try:
            equivalence.signature_hash(signature)
        except (ValueError, TypeError):
            continue
        usable[side] = signature
    if len(usable) == 2:
        result = equivalence.classify_pair(usable["left"], usable["right"], snapshot_id=model.snapshot_id)
        result["review"] = dict(state="pending_review")
    else:
        result = dict(leftId=left, rightId=right, classification="unknown",
                      rationale=diagnostic or "署名候補が未登録、無効、またはパタンの版と不一致です。")
    return dict(out, **sides, comparison=result, mergeAvailable=False)
