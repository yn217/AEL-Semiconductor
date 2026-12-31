"""Append-only, version-bound human review of recorded formal results."""
import json

from sael.analysis.formal_solver import digest


def latest(db, binding, model, index):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='result_reviews'").fetchone():
        return None
    row = db.execute("SELECT body FROM result_reviews WHERE binding=? AND model=? AND ordinal=? "
                     "ORDER BY revision DESC LIMIT 1", (binding, model, index)).fetchone()
    return json.loads(row[0]) if row else None


def coverage(db, binding, model, expected):
    """Count current result reviews without treating model approval as result approval."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='result_reviews'").fetchone():
        return dict(reviewed=0, approved=0, approvedRate=None)
    rows = db.execute("""SELECT v.body,r.body FROM result_reviews v JOIN results r
        ON r.binding=v.binding AND r.model=v.model AND r.ordinal=v.ordinal
        WHERE v.binding=? AND v.model=? AND v.revision=(
          SELECT MAX(w.revision) FROM result_reviews w WHERE w.binding=v.binding
          AND w.model=v.model AND w.ordinal=v.ordinal)""", (binding, model))
    reviewed = approved = 0
    for review_body, result_body in rows:
        review, result = json.loads(review_body), json.loads(result_body)
        if review["resultDigest"] != digest(result):
            continue
        reviewed += 1
        approved += review["decision"] == "APPROVE"
    return dict(reviewed=reviewed, approved=approved,
                approvedRate=approved / expected if expected and reviewed else None)


def plan(db, binding, model, index, actor, reason, decision):
    if decision not in ("APPROVE", "HOLD", "REJECT"):
        raise ValueError("Invalid formal result review decision")
    row = db.execute("SELECT r.body,m.author FROM results r JOIN models m ON m.binding=r.binding "
                     "AND m.digest=r.model WHERE r.binding=? AND r.model=? AND r.ordinal=?",
                     (binding, model, index)).fetchone()
    if not row:
        raise ValueError("Recorded formal result required")
    if actor == row[1]:
        raise ValueError("Independent result reviewer required")
    result = json.loads(row[0])
    if decision == "APPROVE" and result.get("result") not in ("SAT", "UNSAT"):
        raise ValueError("Undecided result cannot be approved")
    previous = latest(db, binding, model, index)
    revision = previous["revision"] + 1 if previous else 1
    result_digest = digest(result)
    token = digest([binding, model, index, result_digest, revision, actor, reason, decision])
    return dict(previewDigest=token, resultDigest=result_digest, revision=revision,
                decision=decision, previous=previous, result=result.get("result"),
                meaning="Human review of this recorded result only; RTL proof is not established.")


def commit(db, binding, model, index, actor, reason, decision, token):
    db.execute("BEGIN IMMEDIATE")
    try:
        preview = plan(db, binding, model, index, actor, reason, decision)
        if token != preview["previewDigest"]:
            raise ValueError("Formal result review preview changed")
        record = dict(revision=preview["revision"], resultDigest=preview["resultDigest"],
                      decision=decision, actor=actor, reason=reason)
        db.execute("INSERT INTO result_reviews VALUES (?,?,?,?,?)",
                   (binding, model, index, record["revision"], json.dumps(record)))
        db.commit()
        return record
    except BaseException:
        db.rollback()
        raise
