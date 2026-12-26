"""SEC-007 intake of a human decomposition and SQLite persistence (CANDIDATE; no AI, no schema/API change).

Intake does not extract conditions from prose: a person (or a later AI stage) supplies the children, this module
assigns IDs, binds evidence, runs the structural checks and hands the result to independent review as PENDING.
"""
import json
from pathlib import Path
import sqlite3
import time

import requirement_atoms as ra

DDL = """
CREATE TABLE IF NOT EXISTS run(runId INTEGER PRIMARY KEY AUTOINCREMENT, groupId TEXT NOT NULL, sourceVersion TEXT NOT NULL,
  perspectiveVersion TEXT NOT NULL, contractVersion TEXT NOT NULL, inputDigest TEXT NOT NULL, stale INTEGER NOT NULL DEFAULT 0,
  createdAt REAL NOT NULL);
CREATE TABLE IF NOT EXISTS attempt(attemptId INTEGER PRIMARY KEY AUTOINCREMENT, runId INTEGER NOT NULL REFERENCES run(runId),
  actor TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL, detail TEXT);
CREATE TABLE IF NOT EXISTS draft(runId INTEGER NOT NULL REFERENCES run(runId), draftId TEXT NOT NULL, body TEXT NOT NULL,
  PRIMARY KEY(runId, draftId));
CREATE TABLE IF NOT EXISTS relation(runId INTEGER NOT NULL REFERENCES run(runId), relId TEXT NOT NULL, body TEXT NOT NULL,
  PRIMARY KEY(runId, relId));
CREATE TABLE IF NOT EXISTS approval(seq INTEGER PRIMARY KEY AUTOINCREMENT, runId INTEGER NOT NULL REFERENCES run(runId),
  draftId TEXT NOT NULL, decision TEXT NOT NULL, actor TEXT NOT NULL, note TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS group_snapshot(runId INTEGER PRIMARY KEY REFERENCES run(runId),
  body TEXT NOT NULL, findings TEXT NOT NULL);
"""


def intake_human_decomposition(spec):
    """spec: groupId, source{text,start}, scope, children[{quote, occurrenceId, locatorRef, trigger, guard, effect, timing, ...}],
    relations, edges, requiredRelations. Returns drafts, group, findings, unresolved count and the handoff state."""
    gid, drafts, ids = spec["groupId"], [], []
    for i, c in enumerate(spec.get("children", []), 1):
        did = c.get("draftId") or "%s-C%03d" % (gid, i)
        ids.append(did)
        unresolved = list(c.get("unresolvedFields", []))
        d = dict(draftId=did, groupId=gid, scope=spec.get("scope", {}),
                 sourceEvidence=c.get("sourceEvidence") or [dict(occurrenceId=c.get("occurrenceId", ""),
                                                                  locatorRef=c.get("locatorRef", ""), quote=c.get("quote", ""))],
                 classification=c.get("classification", "EXPLICIT"), unresolvedFields=unresolved, reviewState="PENDING")
        for k in ("trigger", "guard", "effect", "timing", "type", "numeric", "quantifier", "verificationLinks"):
            if k in c:
                d[k] = c[k]
        drafts.append(d)
    group = {k: spec[k] for k in ("groupId", "source", "sources", "relations", "edges", "transactions", "requiredRelations",
                                   "originalObligations", "decomposedObligations", "assumptions") if k in spec}
    group["children"] = ids
    findings = ra.check_group(group, drafts)
    return dict(drafts=drafts, group=group, findings=findings,
                unresolvedCount=sum(len(d["unresolvedFields"]) for d in drafts),
                handoff=dict(state="PENDING", independentReview="NOT_RUN", approved=False))


class Store:
    def __init__(self, path=":memory:", *, readonly=False):
        self.db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) if readonly else sqlite3.connect(path)
        if not readonly:
            self.db.executescript(DDL)

    def record_run(self, result, sourceVersion, perspectiveVersion, contractVersion, inputDigest, actor, kind="human"):
        """Always inserts a new run; earlier runs, drafts and approvals stay readable."""
        gid = result["group"]["groupId"]
        with self.db:
            for old_id, old_digest, body in self.db.execute(
                    "SELECT r.runId,r.inputDigest,g.body FROM run r JOIN group_snapshot g USING(runId) "
                    "WHERE r.groupId=? AND r.sourceVersion=? AND r.stale=0", (gid, sourceVersion)).fetchall():
                old_group = json.loads(body)
                if (old_group.get("coverageScopeId") == result["group"].get("coverageScopeId")
                        and old_digest != inputDigest):
                    self.db.execute("UPDATE run SET stale=1 WHERE runId=?", (old_id,))
            cur = self.db.execute("INSERT INTO run(groupId,sourceVersion,perspectiveVersion,contractVersion,inputDigest,createdAt)"
                                  " VALUES(?,?,?,?,?,?)", (gid, sourceVersion, perspectiveVersion, contractVersion, inputDigest, time.time()))
            rid = cur.lastrowid
            self.db.execute("INSERT INTO group_snapshot VALUES(?,?,?)",
                            (rid, json.dumps(result["group"], ensure_ascii=False),
                             json.dumps(result["findings"], ensure_ascii=False)))
            self.db.execute("INSERT INTO attempt(runId,actor,kind,status,detail) VALUES(?,?,?,?,?)",
                            (rid, actor, kind, "RECORDED", json.dumps(dict(findings=len(result["findings"])))))
            for d in result["drafts"]:
                self.db.execute("INSERT INTO draft VALUES(?,?,?)", (rid, d["draftId"], json.dumps(d, ensure_ascii=False)))
            for r in result["group"].get("relations", []) + result["group"].get("edges", []):
                self.db.execute("INSERT INTO relation VALUES(?,?,?)", (rid, r["id"], json.dumps(r, ensure_ascii=False)))
        return rid

    def record_attempt(self, run_id, actor, kind, status, detail=None):
        with self.db:
            self.db.execute("INSERT INTO attempt(runId,actor,kind,status,detail) VALUES(?,?,?,?,?)",
                            (run_id, actor, kind, status, json.dumps(detail)))

    def decide(self, run_id, draft_id, decision, actor, note=None):
        if decision not in ra.REVIEW_STATES or decision in ("PENDING", "STALE"):
            raise ValueError("decision must be APPROVED, REJECTED or HELD")
        if self.db.execute("SELECT 1 FROM draft WHERE runId=? AND draftId=?", (run_id, draft_id)).fetchone() is None:
            raise KeyError(draft_id)
        if not actor or not actor.strip():
            raise ValueError("reviewer is required")
        if decision == "APPROVED":
            stale = self.db.execute("SELECT stale FROM run WHERE runId=?", (run_id,)).fetchone()
            snapshot = self.db.execute("SELECT findings FROM group_snapshot WHERE runId=?", (run_id,)).fetchone()
            draft = json.loads(self.db.execute("SELECT body FROM draft WHERE runId=? AND draftId=?",
                                               (run_id, draft_id)).fetchone()[0])
            if stale[0] or snapshot is None or json.loads(snapshot[0]) or ra.validate_draft(draft):
                raise ValueError("stale or structurally unresolved decomposition cannot be approved")
        with self.db:
            self.db.execute("INSERT INTO approval(runId,draftId,decision,actor,note,at) VALUES(?,?,?,?,?,?)",
                            (run_id, draft_id, decision, actor, note, time.time()))

    def approval_history(self, draft_id):
        return self.db.execute("SELECT runId,decision,actor,note FROM approval WHERE draftId=? ORDER BY seq", (draft_id,)).fetchall()

    def set_current_digest(self, group_id, digest):
        """Runs whose input digest differs become STALE; rows are kept, not deleted."""
        with self.db:
            self.db.execute("UPDATE run SET stale=1 WHERE groupId=? AND inputDigest<>?", (group_id, digest))

    def state(self, run_id, draft_id):
        """APPROVED/REJECTED/HELD from history; STALE if the run is stale; otherwise PENDING."""
        stale = self.db.execute("SELECT stale FROM run WHERE runId=?", (run_id,)).fetchone()
        last = self.db.execute("SELECT decision FROM approval WHERE runId=? AND draftId=? ORDER BY seq DESC LIMIT 1",
                               (run_id, draft_id)).fetchone()
        if stale and stale[0]:
            return dict(state="STALE", decidedBefore=last[0] if last else None)
        return dict(state=last[0] if last else "PENDING", decidedBefore=None)

    def versions(self, run_id):
        return self.db.execute("SELECT sourceVersion,perspectiveVersion,contractVersion,inputDigest FROM run WHERE runId=?",
                               (run_id,)).fetchone()

    def attempts(self, run_id):
        return self.db.execute("SELECT actor,kind,status FROM attempt WHERE runId=? ORDER BY attemptId", (run_id,)).fetchall()

    def drafts(self, run_id):
        return [json.loads(r[0]) for r in self.db.execute("SELECT body FROM draft WHERE runId=? ORDER BY draftId", (run_id,))]

    def review_run(self, run_id):
        row = self.db.execute("SELECT groupId,sourceVersion,perspectiveVersion,contractVersion,inputDigest,stale "
                              "FROM run WHERE runId=?", (run_id,)).fetchone()
        if not row:
            raise KeyError(run_id)
        snapshot = self.db.execute("SELECT body,findings FROM group_snapshot WHERE runId=?", (run_id,)).fetchone()
        return dict(runId=run_id, groupId=row[0], sourceVersion=row[1], perspectiveVersion=row[2],
                    contractVersion=row[3], inputDigest=row[4], stale=bool(row[5]),
                    group=json.loads(snapshot[0]) if snapshot else None,
                    findings=json.loads(snapshot[1]) if snapshot else [dict(code="LEGACY_GROUP_MISSING")],
                    drafts=[dict(d, currentReview=self.state(run_id, d["draftId"])) for d in self.drafts(run_id)])
