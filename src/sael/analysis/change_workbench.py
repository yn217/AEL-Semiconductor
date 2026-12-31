"""SEC-028 revision-bound impact analysis with a persistent bounded frontier."""
import hashlib
import json
import re
import sqlite3
import time

from ai_task_planner import canonical, digest
from reference_workbench import scope_binding
from security_confidentiality import check_relative_path

KINDS = {
    "CHG-001": "追加", "CHG-002": "削除", "CHG-003": "移動", "CHG-004": "表記",
    "CHG-005": "条件", "CHG-006": "動作", "CHG-007": "禁止", "CHG-008": "例外",
    "CHG-009": "優先順位", "CHG-010": "数値", "CHG-011": "幅", "CHG-012": "時間",
    "CHG-013": "状態", "CHG-014": "遷移", "CHG-015": "Reset", "CHG-016": "Clock",
    "CHG-017": "Interface", "CHG-018": "資源", "CHG-019": "参照", "CHG-020": "図表",
    "CHG-021": "適用範囲", "CHG-022": "用語", "CHG-023": "分割統合", "CHG-024": "意味未確定",
}
HINTS = {
    "CHG-005": r"条件|\bif\b|\bwhen\b", "CHG-006": r"更新|受理|\baccept\b|update",
    "CHG-007": r"禁止|しない|inhibit|shall not", "CHG-008": r"例外|特例|except",
    "CHG-009": r"優先|競合|priority|conflict", "CHG-010": r"\d",
    "CHG-011": r"bit|幅", "CHG-012": r"cycle|サイクル|timeout|時間",
    "CHG-013": r"state|状態", "CHG-014": r"遷移|transition",
    "CHG-015": r"reset|リセット", "CHG-016": r"clock|クロック",
    "CHG-017": r"interface|handshake|信号", "CHG-018": r"buffer|fifo|資源|queue",
    "CHG-019": r"参照|reference|https?://", "CHG-020": r"図|表|波形|diagram",
    "CHG-021": r"profile|適用|instance", "CHG-022": r"定義|definition|用語",
}


def db_open(root):
    rel = ".sael/coverage/changes.sqlite3"
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, rel + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY,binding TEXT,body TEXT,state TEXT,created REAL);
      CREATE TABLE IF NOT EXISTS changes(plan TEXT,id TEXT,body TEXT,PRIMARY KEY(plan,id));
      CREATE TABLE IF NOT EXISTS nodes(plan TEXT,id TEXT,body TEXT,PRIMARY KEY(plan,id));
      CREATE TABLE IF NOT EXISTS edges(plan TEXT,src TEXT,dst TEXT,ref TEXT,PRIMARY KEY(plan,src,dst,ref));
      CREATE INDEX IF NOT EXISTS edge_src ON edges(plan,src);
      CREATE INDEX IF NOT EXISTS edge_dst ON edges(plan,dst,src,ref);
      CREATE TABLE IF NOT EXISTS graph_links(plan TEXT,side TEXT,signature TEXT,point TEXT,
        PRIMARY KEY(plan,side,signature,point));
      CREATE TABLE IF NOT EXISTS graph_changes(plan TEXT,point TEXT,side TEXT,signature TEXT,
        PRIMARY KEY(plan,point,side,signature));
      CREATE TABLE IF NOT EXISTS frontier(plan TEXT,id TEXT,depth INTEGER,root TEXT,via TEXT,ref TEXT,
        done INTEGER DEFAULT 0,PRIMARY KEY(plan,id));
      CREATE INDEX IF NOT EXISTS frontier_ready ON frontier(plan,done,depth,id);
      CREATE TABLE IF NOT EXISTS reviews(plan TEXT PRIMARY KEY,actor TEXT,reason TEXT,token TEXT,at REAL);
      CREATE TABLE IF NOT EXISTS events(plan TEXT,kind TEXT,actor TEXT,reason TEXT,at REAL);
      CREATE TABLE IF NOT EXISTS impacts(plan TEXT,id TEXT,body TEXT,state TEXT,PRIMARY KEY(plan,id));
      CREATE INDEX IF NOT EXISTS impact_state ON impacts(plan,state,id);
      CREATE TABLE IF NOT EXISTS progress(plan TEXT PRIMARY KEY,cursor INTEGER,impactDigest TEXT);
      CREATE TABLE IF NOT EXISTS resolutions(plan TEXT,id TEXT,body TEXT,author TEXT,reviewer TEXT,
        PRIMARY KEY(plan,id));
      CREATE TABLE IF NOT EXISTS requeue_cache(plan TEXT PRIMARY KEY,body TEXT NOT NULL);
    """)
    return db


def readonly(root, name):
    rel = ".sael/coverage/" + name
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm"):
        check_relative_path(root, rel + suffix)
    if not path.is_file():
        raise ValueError("source store unavailable: " + name)
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def identity_rows(root, scope):
    db = readonly(root, "identity.sqlite3")
    out = []
    try:
        entries = scope["entries"]
        for start in range(0, len(entries), 400):
            chunk = entries[start:start+400]
            ids = [e["occurrenceId"] for e in chunk if e.get("occurrenceId")]
            rows = {}
            if ids:
                q = ",".join("?" for _ in ids)
                for oid, sid, content, norm, locator, context, kind in db.execute(
                    "SELECT occurrence_id,source_id,content_hash,norm_hash,locator,context_hash,kind "
                    "FROM occurrences WHERE occurrence_id IN (" + q + ")", ids):
                    rows[oid] = dict(sourceId=sid, content=content, normalized=norm, locator=locator,
                                     context=context, kind=kind)
            for e in chunk:
                r = rows.get(e.get("occurrenceId"))
                if r and r["sourceId"] and r["sourceId"] == e.get("elementId"):
                    out.append(dict(r, occurrenceId=e["occurrenceId"], entryId=e["entryId"], document=e["sourceId"]))
                else:
                    out.append(dict(sourceId=None, occurrenceId=e.get("occurrenceId"),
                                    entryId=e["entryId"], document=e["sourceId"]))
        return out
    finally:
        db.close()


def stamp(scope):
    # Bind input expectations while allowing result/review state to advance.
    inputs = hashlib.sha256()
    for entry in sorted(scope.get("entries", []), key=lambda e: e["entryId"]):
        inputs.update(canonical([entry.get(k) for k in ("entryId", "occurrenceId", "processingRole",
            "inputDigest", "contextDigest", "dependencyProof")]).encode("utf8"))
    return digest([[scope.get(k) for k in ("coverageScopeId", "snapshotId", "profileId", "generation",
        "inventoryDigest", "decompositionDigest", "policyVersion", "denominatorState")], inputs.hexdigest()])


def reusable_input(previous, current, policy):
    """Require a complete, matching dependency proof bound to the old result.

    Matching source text and input hashes alone cannot establish that shared
    constraints, evaluator behavior, or RTL/test artifacts stayed unchanged.
    """
    old = previous.get("dependencyProof") or {}
    new = current.get("dependencyProof") or {}
    recorded = previous.get("resultDependencyProof") or {}
    fields = ("dependencyDigest", "artifactDigests", "evaluator", "policy")
    return bool(policy and old.get("complete") is True and new.get("complete") is True and
        recorded == old and all(old.get(k) and old.get(k) == new.get(k) for k in fields) and
        old["policy"] == policy and previous.get("inputDigest") and
        previous.get("inputDigest") == current.get("inputDigest") == previous.get("resultInputDigest") and
        previous.get("contextDigest") and previous.get("contextDigest") == current.get("contextDigest") ==
        previous.get("resultContextDigest"))


def classify(a, b):
    if not a: return ["CHG-001"]
    if not b: return ["CHG-002"]
    kinds = []
    if a.get("content") == b.get("content"):
        if a.get("locator") != b.get("locator"): kinds.append("CHG-003")
        if a.get("context") != b.get("context"): kinds.append("CHG-021")
    elif a.get("normalized") == b.get("normalized"):
        kinds.append("CHG-004")
    else:
        # Removed constraints matter as much as newly introduced constraints.
        # These are candidate labels and do not establish semantic impact.
        text = (a.get("text") or "") + "\n" + (b.get("text") or "")
        kinds.extend(k for k, pattern in HINTS.items() if re.search(pattern, text, re.I))
        kinds.append("CHG-024")
    return sorted(set(kinds))


def correspond(root, old, new):
    before, after = {}, {}
    for scope, target in ((old, before), (new, after)):
        rows = identity_rows(root, scope)
        entry_state = {e["entryId"]: e for e in scope["entries"]}
        for row in rows:
            entry = entry_state[row["entryId"]]
            row["inputDigest"] = entry.get("inputDigest")
            row["contextDigest"] = entry.get("contextDigest")
            row["resultInputDigest"] = entry.get("resultInputDigest")
            row["resultContextDigest"] = entry.get("resultContextDigest")
            row["dependencyProof"] = entry.get("dependencyProof")
            row["resultDependencyProof"] = entry.get("resultDependencyProof")
            sid = row.get("sourceId") or "unresolved:" + row["entryId"]
            target.setdefault(sid, []).append(row)
    result = []
    identity = readonly(root, "identity.sqlite3")
    for sid in sorted(before.keys() | after.keys()):
        a, b = before.get(sid, []), after.get(sid, [])
        if len(a) > 1 or len(b) > 1 or sid.startswith("unresolved:"):
            state = "AMBIGUOUS" if not sid.startswith("unresolved:") else "UNRESOLVED"
            kinds = ["CHG-024"]
        else:
            x, y = a[0] if a else None, b[0] if b else None
            if not x: state = "ADDED"
            elif not y: state = "DELETED"
            elif x.get("content") == y.get("content") and x.get("context") == y.get("context"):
                state = "MOVED" if x.get("locator") != y.get("locator") else "UNCHANGED"
            else: state = "MODIFIED"
            if y and x and x.get("content") != y.get("content") and x.get("normalized") != y.get("normalized"):
                def with_text(item):
                    row = identity.execute("SELECT text FROM occurrences WHERE occurrence_id=?", (item["occurrenceId"],)).fetchone()
                    return dict(item, text=(row[0] or "") if row else "")
                x, y = with_text(x), with_text(y)
            kinds = [] if state == "UNCHANGED" else classify(x, y)
        result.append(dict(sourceId=sid, state=state, kinds=kinds,
                           before=[{k:v for k,v in x.items() if k != "text"} for x in a],
                           after=[{k:v for k,v in x.items() if k != "text"} for x in b]))
    identity.close()
    old_ids = {x["occurrenceId"]: r for r in result for x in r["before"] if x.get("occurrenceId")}
    new_ids = {x["occurrenceId"]: r for r in result for x in r["after"] if x.get("occurrenceId")}
    db = readonly(root, "identity.sqlite3")
    try:
        pairs = [(a, b, rel) for a, b, rel in db.execute(
            "SELECT from_occurrence,to_occurrence,relation FROM lineage WHERE decision IN "
            "('AUTO_CONFIRMED','HUMAN_CONFIRMED') AND supersedes IS NULL")
            if a in old_ids and b in new_ids and rel in ("SPLIT", "MERGED")]
    finally:
        db.close()
    for a, b, rel in pairs:
        for r in (old_ids[a], new_ids[b]):
            r["state"] = rel
            r["kinds"] = sorted(set(r["kinds"]) | {"CHG-023"})
    return result


def old_scope(root, scope, generation):
    from source_coverage_store import SourceCoverageStore
    path = check_relative_path(root, ".sael/coverage/source.sqlite3")
    if not path.is_file() or type(generation) is not int or generation >= scope["generation"]:
        raise ValueError("historical generation required")
    store = SourceCoverageStore(path, readonly=True)
    try:
        old = store.load_scope(scope["coverageScopeId"], generation)
    finally:
        store.close()
    if old.get("projectId") != scope.get("projectId") or old["profileId"] != scope["profileId"]:
        raise ValueError("historical scope mismatch")
    return old


def graph_version(root, scope):
    try:
        db = readonly(root, "semantic-graph.sqlite3")
    except ValueError:
        return None
    try:
        row = db.execute("SELECT version,digest FROM versions WHERE binding=? ORDER BY version DESC LIMIT 1",
                         (scope_binding(scope),)).fetchone()
        return list(row) if row else None
    finally:
        db.close()


def graph_file(root):
    return check_relative_path(root, ".sael/coverage/semantic-graph.sqlite3")


def event(db, pid, kind, actor, reason):
    db.execute("INSERT INTO events VALUES (?,?,?,?,?)", (pid, kind, actor, reason, time.time()))


def load_plan(db, pid, scope):
    row = db.execute("SELECT binding,body,state FROM plans WHERE id=?", (pid,)).fetchone()
    if not row or row[0] != scope_binding(scope) or digest(json.loads(row[1])) != pid:
        raise ValueError("change plan unavailable")
    return json.loads(row[1]), row[2]


def fresh(root, scope, body):
    old = old_scope(root, scope, body["oldGeneration"])
    if stamp(old) != body["oldStamp"] or stamp(scope) != body["newStamp"] or \
            graph_version(root, old) != body["oldGraph"] or graph_version(root, scope) != body["newGraph"]:
        raise ValueError("change plan stale")
    return old


def add_graph(db, root, pid, scope, version, side):
    if not version:
        return
    graph = readonly(root, "semantic-graph.sqlite3")
    binding = scope_binding(scope)
    try:
        for ordinal, src, dst, raw in graph.execute("""SELECT e.ordinal,e.src,e.dst,e.body FROM graph_edges e
                WHERE e.binding=? AND e.version=(SELECT MAX(x.version) FROM graph_edges x
                WHERE x.binding=e.binding AND x.ordinal=e.ordinal AND x.version<=?
                AND x.version>=(SELECT MAX(v.version) FROM versions v WHERE v.binding=e.binding
                  AND v.version<=? AND v.body IS NOT NULL)) ORDER BY e.ordinal""",
                (binding, version[0], version[0])):
            edge = json.loads(raw)
            ref = edge.get("edgeId") or str(ordinal)
            points = [p for p in (src, dst, *edge.get("sourceOccurrenceRefs", [])) if p]
            signature = digest([src, dst, edge])
            db.executemany("INSERT OR IGNORE INTO graph_links VALUES (?,?,?,?)",
                           ((pid, side, signature, point) for point in points))
            for point in points:
                db.execute("INSERT OR IGNORE INTO nodes VALUES (?,?,?)",
                           (pid, point, canonical(dict(kind="GRAPH", id=point))))
            # Direction and relation semantics may be incomplete. Traverse both directions.
            for point in points:
                for target in points:
                    if point != target:
                        db.execute("INSERT OR IGNORE INTO edges VALUES (?,?,?,?)", (pid, point, target, ref))
    finally:
        graph.close()


def seed_graph_delta(db, pid):
    """Seed both endpoints of added and removed dependencies, including source anchors."""
    db.execute("""INSERT OR IGNORE INTO graph_changes(plan,point,side,signature)
        SELECT plan,point,side,signature FROM graph_links g WHERE plan=? AND NOT EXISTS (
          SELECT 1 FROM graph_links other WHERE other.plan=g.plan AND other.side!=g.side
          AND other.signature=g.signature AND other.point=g.point)""", (pid,))
    db.execute("""INSERT OR IGNORE INTO frontier(plan,id,depth,root,via,ref)
        SELECT plan,point,0,point,NULL,NULL FROM graph_changes WHERE plan=?""", (pid,))


def build(root, scope, db, generation, actor, reason):
    old = old_scope(root, scope, generation)
    changes = correspond(root, old, scope)
    old_graph, new_graph = graph_version(root, old), graph_version(root, scope)
    body = dict(version="SEC028-2", oldGeneration=generation, oldSnapshot=old["snapshotId"],
                newSnapshot=scope["snapshotId"], oldStamp=stamp(old), newStamp=stamp(scope),
                oldGraph=old_graph, newGraph=new_graph, policy="CONSERVATIVE-1",
                policyVersion=scope.get("policyVersion"),
                samePolicy=old.get("policyVersion") == scope.get("policyVersion") and bool(scope.get("policyVersion")),
                changedCount=sum(c["state"] != "UNCHANGED" for c in changes))
    pid = digest(body)
    if db.execute("SELECT 1 FROM plans WHERE id=?", (pid,)).fetchone():
        return dict(planId=pid, replayed=True)
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("INSERT INTO plans VALUES (?,?,?,?,?)", (pid, scope_binding(scope), canonical(body), "IMPACT_ANALYSIS", time.time()))
        seeds = set()
        for change in changes:
            sid = change["sourceId"]
            db.execute("INSERT INTO changes VALUES (?,?,?)", (pid, sid, canonical(change)))
            for side in ("before", "after"):
                for item in change[side]:
                    oid, eid = item.get("occurrenceId"), item.get("entryId")
                    if not oid or not eid:
                        continue
                    for ident, kind in ((oid, "OCCURRENCE"), (eid, "OBLIGATION")):
                        db.execute("INSERT OR IGNORE INTO nodes VALUES (?,?,?)",
                                   (pid, ident, canonical(dict(kind=kind, id=ident, side=side))))
                    db.execute("INSERT OR IGNORE INTO edges VALUES (?,?,?,?)", (pid, oid, eid, "SOURCE_BINDING"))
                    if change["state"] != "UNCHANGED":
                        seeds.add(oid)
        add_graph(db, root, pid, old, old_graph, "OLD")
        add_graph(db, root, pid, scope, new_graph, "NEW")
        seed_graph_delta(db, pid)
        for seed in sorted(seeds):
            db.execute("INSERT OR IGNORE INTO frontier(plan,id,depth,root,via,ref) VALUES (?,?,0,?,NULL,NULL)",
                       (pid, seed, seed))
        event(db, pid, "DISCOVERED", actor, reason)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return dict(planId=pid, state="IMPACT_ANALYSIS", seeds=len(seeds),
                graphComplete=False, fallback="ALL_CURRENT_OBLIGATIONS_IF_CHANGED")


def step(db, pid, limit):
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("invalid frontier batch")
    db.execute("BEGIN IMMEDIATE")
    try:
        rows = db.execute("SELECT id,depth,root FROM frontier WHERE plan=? AND done=0 ORDER BY depth,id LIMIT ?",
                          (pid, limit)).fetchall()
        for node, depth, root in rows:
            db.execute("""INSERT OR IGNORE INTO frontier(plan,id,depth,root,via,ref)
                SELECT plan,dst,?,?,src,ref FROM edges WHERE plan=? AND src=?""", (depth+1, root, pid, node))
            db.execute("UPDATE frontier SET done=1 WHERE plan=? AND id=?", (pid, node))
        remaining = db.execute("SELECT COUNT(*) FROM frontier WHERE plan=? AND done=0", (pid,)).fetchone()[0]
        if not remaining:
            db.execute("UPDATE plans SET state='FINALIZING' WHERE id=?", (pid,))
        db.commit()
        return dict(processed=len(rows), frontier=remaining, state="IMPACT_ANALYSIS" if remaining else "REVIEW_PENDING")
    except BaseException:
        db.rollback()
        raise


def path_page(db, pid, target, offset=0, limit=50):
    """Inspect a recorded traversal without enumerating cyclic paths.

    Alternatives are incoming edges from the previous BFS depth. They are
    candidate shortest-path predecessors, not semantic equivalence proofs.
    """
    if (not isinstance(target, str) or not target or len(target) > 1000
            or type(offset) is not int or not 0 <= offset <= 10**9
            or type(limit) is not int or not 1 <= limit <= 100):
        raise ValueError("invalid path page")
    row = db.execute("SELECT depth,root,via,ref,done FROM frontier WHERE plan=? AND id=?",
                     (pid, target)).fetchone()
    if not row:
        return dict(target=target, reached=False, alternatives=[], nextOffset=None)
    depth, root, via, ref, done = row
    count = db.execute("""SELECT COUNT(*) FROM edges e JOIN frontier f
        ON f.plan=e.plan AND f.id=e.src WHERE e.plan=? AND e.dst=? AND f.depth=?""",
        (pid, target, depth-1)).fetchone()[0]
    alternatives = db.execute("""SELECT e.src,e.ref FROM edges e JOIN frontier f
        ON f.plan=e.plan AND f.id=e.src WHERE e.plan=? AND e.dst=? AND f.depth=?
        ORDER BY e.src,e.ref LIMIT ? OFFSET ?""", (pid, target, depth-1, limit, offset)).fetchall()
    graph_seed = db.execute("SELECT side,signature FROM graph_changes WHERE plan=? AND point=? ORDER BY side,signature LIMIT 1",
                            (pid, root)).fetchone()
    return dict(target=target, reached=True, depth=depth, root=root, via=via, edge=ref,
                rootChange=dict(kind="GRAPH_DELTA", side=graph_seed[0], signature=graph_seed[1]) if graph_seed else None,
                processed=bool(done), alternativeCount=count,
                alternatives=[dict(node=n, edge=e) for n,e in alternatives],
                nextOffset=offset+limit if offset+limit<count else None)


def component_page(db, pid, target, offset=0, limit=50, visit_limit=10000):
    """Find the SCC in the stored traversal graph by forward/reverse reachability.

    A bounded search cannot certify a component when either frontier is cut.
    The graph includes conservative reverse edges; this is not a hardware loop
    detector or proof of semantic dependence.
    """
    if (not isinstance(target, str) or not target or len(target) > 1000
            or type(offset) is not int or not 0 <= offset <= 10**9
            or type(limit) is not int or not 1 <= limit <= 100
            or type(visit_limit) is not int or not 1 <= visit_limit <= 10000):
        raise ValueError("invalid component page")
    if not db.execute("SELECT 1 FROM nodes WHERE plan=? AND id=? UNION ALL "
                      "SELECT 1 FROM frontier WHERE plan=? AND id=? LIMIT 1",
                      (pid, target, pid, target)).fetchone():
        return dict(target=target, status="UNRESOLVED", members=[], nextOffset=None)

    def reachable(source, destination):
        # Column names are internal constants, never request values.
        sql = f"""WITH RECURSIVE reach(id) AS (
            SELECT ? UNION SELECT e.{destination} FROM edges e JOIN reach r ON e.{source}=r.id
            WHERE e.plan=? LIMIT ?) SELECT id FROM reach"""
        return {row[0] for row in db.execute(sql, (target, pid, visit_limit+1))}

    forward, backward = reachable("src", "dst"), reachable("dst", "src")
    if len(forward) > visit_limit or len(backward) > visit_limit:
        return dict(target=target, status="FRONTIER_LIMIT", forwardVisited=len(forward),
                    reverseVisited=len(backward), members=[], nextOffset=None)
    members = sorted(forward & backward)
    end = min(offset+limit, len(members))
    return dict(target=target, status="COMPLETE", memberCount=len(members),
                cyclic=len(members)>1 or bool(db.execute(
                    "SELECT 1 FROM edges WHERE plan=? AND src=? AND dst=? LIMIT 1",
                    (pid, target, target)).fetchone()), members=members[offset:end],
                nextOffset=end if end<len(members) else None)


def summary(db, pid):
    states = dict(db.execute("""SELECT json_extract(body,'$.state'),COUNT(*)
        FROM changes WHERE plan=? GROUP BY json_extract(body,'$.state')""", (pid,)))
    frontier = db.execute("SELECT COUNT(*) FROM frontier WHERE plan=? AND done=0", (pid,)).fetchone()[0]
    reached = db.execute("SELECT COUNT(*) FROM frontier WHERE plan=? AND done=1", (pid,)).fetchone()[0]
    progress = db.execute("SELECT cursor,impactDigest FROM progress WHERE plan=?", (pid,)).fetchone()
    cursor, complete = (progress[0], bool(progress[1])) if progress else ("", False)
    expected = sum(n for state,n in states.items() if state != "UNCHANGED")
    analyzed = db.execute("""SELECT COUNT(*) FROM changes WHERE plan=?
        AND json_extract(body,'$.state')!='UNCHANGED' AND (? OR id<=?)""",
        (pid, complete, cursor or "")).fetchone()[0]
    reviewed = bool(db.execute("SELECT 1 FROM reviews WHERE plan=?", (pid,)).fetchone())
    coverage = dict(expected=expected, analyzed=analyzed, approved=analyzed if reviewed else 0,
        analysisRate=analyzed/expected if expected else None,
        approvalRate=analyzed/expected if expected and reviewed else (0 if expected else None),
        analysisComplete=complete, approvalScope="PLAN", planApproved=reviewed)
    graph_points = db.execute("SELECT COUNT(DISTINCT point) FROM graph_changes WHERE plan=?", (pid,)).fetchone()[0]
    return dict(changes=states, frontier=frontier, reached=reached, graphChangedPoints=graph_points, graphComplete=False,
                changeCoverage=coverage, fallback="ALL_CURRENT_OBLIGATIONS_IF_CHANGED")


def change_coverage_page(db, pid, kind, offset=0, limit=50):
    """List changed sources still needing analysis or plan approval."""
    if (kind not in ("UNANALYZED", "UNAPPROVED") or type(offset) is not int
            or not 0 <= offset <= 10**9 or type(limit) is not int or not 1 <= limit <= 100):
        raise ValueError("invalid change coverage page")
    progress = db.execute("SELECT cursor,impactDigest FROM progress WHERE plan=?", (pid,)).fetchone()
    cursor, complete = (progress[0], bool(progress[1])) if progress else ("", False)
    approved = bool(db.execute("SELECT 1 FROM reviews WHERE plan=?", (pid,)).fetchone())
    rows = db.execute("""SELECT id,json_extract(body,'$.state') FROM changes WHERE plan=?
        AND json_extract(body,'$.state')!='UNCHANGED'
        AND ((?='UNANALYZED' AND NOT ? AND id>?) OR (?='UNAPPROVED' AND NOT ?))
        ORDER BY id LIMIT ? OFFSET ?""",
        (pid, kind, complete, cursor or "", kind, approved, limit+1, offset)).fetchall()
    return dict(items=[dict(sourceId=i, state=s) for i,s in rows[:limit]],
                nextOffset=offset+limit if len(rows)>limit else None)


def requeue_manifest(db, pid, scope, body, offset=0, limit=50):
    db.execute("BEGIN IMMEDIATE")
    try:
        result = _requeue_manifest(db, pid, scope, body, offset, limit)
        db.commit()
        return result
    except BaseException:
        db.rollback()
        raise


def _requeue_manifest(db, pid, scope, body, offset, limit):
    """Export current primary targets separately from dependency-review work.

    Entry IDs are source-coverage targets. SEC-027 must bind them to its
    current task/Pass obligations before execution.
    """
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("invalid requeue page")
    entries = {e["entryId"]: e for e in scope["entries"] if e.get("processingRole", "PRIMARY") == "PRIMARY"}
    def item_for(ident, raw):
        impact = json.loads(raw)
        entry = entries.get(ident)
        if entry:
            action = "VERIFY_REUSE" if impact["classification"] == "UNCHANGED_PROVEN" else "REANALYZE"
            return dict(targetRef=ident, kind="PRIMARY", action=action, classification=impact["classification"],
                occurrenceId=entry.get("occurrenceId"), inputDigest=entry.get("inputDigest"),
                contextDigest=entry.get("contextDigest"), dependencyProof=entry.get("dependencyProof"))
        kind = "DEPENDENCY_REVIEW" if ident.startswith("GRAPH:") else "UNRESOLVED"
        return dict(targetRef=ident, kind=kind, action="REVIEW_DEPENDENCY", classification=impact["classification"])

    cached = db.execute("SELECT body FROM requeue_cache WHERE plan=?", (pid,)).fetchone()
    if cached:
        meta = json.loads(cached[0])
    else:
        h = hashlib.sha256(canonical([pid, body["newStamp"], body["policy"]]).encode("utf8"))
        counts = dict(reanalyze=0, verifyReuse=0, dependencyReview=0, superseded=0, unresolved=0)
        for ident, raw, state in db.execute("SELECT id,body,state FROM impacts WHERE plan=? ORDER BY id", (pid,)):
            if state == "SUPERSEDED":
                counts["superseded"] += 1
            if state != "PENDING":
                continue
            item = item_for(ident, raw)
            category = ("verifyReuse" if item["action"] == "VERIFY_REUSE" else "reanalyze") if item["kind"] == "PRIMARY" \
                else "dependencyReview" if item["kind"] == "DEPENDENCY_REVIEW" else "unresolved"
            counts[category] += 1
            h.update(canonical(item).encode("utf8"))
        meta = dict(manifestDigest=h.hexdigest(), counts=counts,
                    total=sum(counts[k] for k in ("reanalyze", "verifyReuse", "dependencyReview", "unresolved")))
        db.execute("INSERT OR REPLACE INTO requeue_cache VALUES (?,?)", (pid, canonical(meta)))
    rows = db.execute("SELECT id,body FROM impacts WHERE plan=? AND state='PENDING' ORDER BY id LIMIT ? OFFSET ?",
                      (pid, limit, offset)).fetchall()
    return dict(planId=pid, **meta, items=[item_for(i, raw) for i, raw in rows],
                nextOffset=offset+limit if offset+limit < meta["total"] else None, executionReady=False,
                requiredBinding="SEC-027 current task and Pass obligations")


def finalize(db, pid, body, limit):
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("invalid batch")
    if db.execute("SELECT 1 FROM frontier WHERE plan=? AND done=0 LIMIT 1", (pid,)).fetchone():
        raise ValueError("impact frontier remains")
    db.execute("BEGIN IMMEDIATE")
    try:
        progress = db.execute("SELECT cursor,impactDigest FROM progress WHERE plan=?", (pid,)).fetchone()
        cursor = progress[0] if progress else ""
        if progress and progress[1]:
            db.commit()
            return dict(state="REVIEW_PENDING", complete=True, impactDigest=progress[1])
        rows = db.execute("SELECT id,body FROM changes WHERE plan=? AND id>? ORDER BY id LIMIT ?",
                          (pid, cursor or "", limit)).fetchall()
        changed = bool(body["changedCount"])
        unchanged_scope = not changed and body["oldGraph"] == body["newGraph"] and bool(body["newGraph"]) and body["samePolicy"]
        for sid, raw in rows:
            change = json.loads(raw)
            for item in change["after"]:
                eid = item["entryId"]
                reached = db.execute("SELECT root,via,ref,depth FROM frontier WHERE plan=? AND id=? AND done=1",
                                     (pid, eid)).fetchone()
                direct = change["state"] != "UNCHANGED"
                previous = change["before"][0] if len(change["before"]) == 1 else {}
                same_input = reusable_input(previous, item, body.get("policyVersion"))
                classification = ("DIRECT_CHANGED" if direct else "INDIRECT_IMPACT" if reached else
                                  "UNCHANGED_PROVEN" if unchanged_scope and same_input else "POTENTIAL_IMPACT")
                impact = dict(targetRef=eid, sourceId=sid, classification=classification,
                    action="VERIFY_REUSE" if classification == "UNCHANGED_PROVEN" else "REANALYZE",
                    path=dict(root=reached[0], via=reached[1], edge=reached[2], depth=reached[3]) if reached else None,
                    evidenceState="PENDING")
                db.execute("INSERT OR IGNORE INTO impacts VALUES (?,?,?,?)", (pid, eid, canonical(impact), "PENDING"))
            for item in change["before"]:
                if not change["after"]:
                    eid = "OLD:" + item["entryId"]
                    impact = dict(targetRef=item["entryId"], sourceId=sid, classification="DIRECT_CHANGED",
                                  action="SUPERSEDE", evidenceState="HISTORICAL")
                    db.execute("INSERT OR IGNORE INTO impacts VALUES (?,?,?,?)", (pid, eid, canonical(impact), "SUPERSEDED"))
        cursor = rows[-1][0] if rows else cursor
        more = db.execute("SELECT 1 FROM changes WHERE plan=? AND id>? LIMIT 1", (pid, cursor or "")).fetchone()
        dg = None
        if not more:
            for ident, in db.execute("SELECT id FROM nodes WHERE plan=? AND json_extract(body,'$.kind')='GRAPH'", (pid,)):
                if not changed and unchanged_scope:
                    continue
                reached = db.execute("SELECT root,via,ref,depth FROM frontier WHERE plan=? AND id=? AND done=1",
                                     (pid, ident)).fetchone()
                target = "GRAPH:" + ident
                impact = dict(targetRef=ident, classification="INDIRECT_IMPACT" if reached else "POTENTIAL_IMPACT",
                    action="REVIEW_DEPENDENCY", path=dict(root=reached[0], via=reached[1], edge=reached[2],
                    depth=reached[3]) if reached else None, evidenceState="PENDING")
                db.execute("INSERT OR IGNORE INTO impacts VALUES (?,?,?,?)", (pid, target, canonical(impact), "PENDING"))
            h = hashlib.sha256()
            for ident, raw in db.execute("SELECT id,body FROM impacts WHERE plan=? ORDER BY id", (pid,)):
                h.update(canonical([ident, json.loads(raw)]).encode("utf8"))
            dg = h.hexdigest()
            db.execute("UPDATE plans SET state='REVIEW_PENDING' WHERE id=?", (pid,))
        db.execute("INSERT OR REPLACE INTO progress VALUES (?,?,?)", (pid, cursor, dg))
        db.commit()
        return dict(state="IMPACT_ANALYSIS" if more else "REVIEW_PENDING", complete=not bool(more), impactDigest=dg)
    except BaseException:
        db.rollback()
        raise


def human(actor):
    return isinstance(actor, str) and bool(actor.strip()) and actor.lower() != "ai" and not actor.lower().startswith("ai:")


def action(root, scope, operation, actor, reason, payload):
    db = db_open(root)
    try:
        if not human(actor) or not reason:
            raise ValueError("human actor and reason required")
        if operation == "change-catalog":
            return dict(kinds=KINDS, classifications=["DIRECT_CHANGED", "INDIRECT_IMPACT", "POTENTIAL_IMPACT",
                "UNCHANGED_PROVEN", "UNRESOLVED"])
        if operation == "change-build":
            return build(root, scope, db, payload.get("oldGeneration"), actor, reason)
        if operation == "change-history":
            return dict(plans=[dict(id=i, state=s, created=t) for i, s, t in db.execute(
                "SELECT id,state,created FROM plans WHERE binding=? ORDER BY created DESC LIMIT 100", (scope_binding(scope),))])
        pid = payload.get("planId")
        body, state = load_plan(db, pid, scope)
        if body.get("version") != "SEC028-2" and operation not in (
                "change-summary", "change-detail", "change-impact-page", "change-coverage-page",
                "change-path", "change-component", "change-resolution-page"):
            raise ValueError("change plan uses an older graph traversal; rebuild required")
        fresh(root, scope, body)
        if operation == "change-summary":
            return dict(planId=pid, state=state, oldSnapshot=body["oldSnapshot"], newSnapshot=body["newSnapshot"],
                        oldGeneration=body["oldGeneration"], **summary(db, pid))
        if operation == "change-coverage-page":
            return change_coverage_page(db, pid, payload.get("kind"), payload.get("offset", 0),
                                        payload.get("limit", 50))
        if operation == "change-path":
            return path_page(db, pid, payload.get("targetRef"), payload.get("offset", 0),
                             payload.get("limit", 50))
        if operation == "change-component":
            return component_page(db, pid, payload.get("targetRef"), payload.get("offset", 0),
                                  payload.get("limit", 50))
        if operation == "change-detail":
            sid = payload.get("sourceId")
            row = db.execute("SELECT body FROM changes WHERE plan=? AND id=?", (pid, sid)).fetchone()
            if not row:
                raise ValueError("source change unavailable")
            change = json.loads(row[0])
            identity = readonly(root, "identity.sqlite3")
            try:
                for side in ("before", "after"):
                    for item in change[side]:
                        text = identity.execute("SELECT text FROM occurrences WHERE occurrence_id=? AND content_hash=?",
                            (item.get("occurrenceId"), item.get("content"))).fetchone()
                        item["text"] = (text[0] or "")[:100000] if text else None
                        item["truncated"] = bool(text and len(text[0] or "") > 100000)
                        impact = db.execute("SELECT body,state FROM impacts WHERE plan=? AND id=?",
                                            (pid, item["entryId"])).fetchone()
                        if impact:
                            item["impact"] = dict(**json.loads(impact[0]), state=impact[1])
            finally:
                identity.close()
            return dict(planId=pid, change=change)
        if operation == "change-step":
            if state != "IMPACT_ANALYSIS":
                raise ValueError("impact exploration already finished")
            return step(db, pid, payload.get("limit", 200))
        if operation == "change-finalize":
            if state != "FINALIZING":
                raise ValueError("plan is not ready for finalization")
            return finalize(db, pid, body, payload.get("limit", 200))
        if operation in ("change-page", "change-requeue"):
            offset = payload.get("offset", 0)
            if type(offset) is not int or offset < 0:
                raise ValueError("invalid offset")
            if operation == "change-requeue" and state != "APPLIED":
                raise ValueError("approved applied plan required")
            if operation == "change-requeue":
                return requeue_manifest(db, pid, scope, body, offset, payload.get("limit", 50))
            if operation == "change-page":
                rows = db.execute("SELECT id,body FROM changes WHERE plan=? ORDER BY id LIMIT 51 OFFSET ?", (pid, offset)).fetchall()
                return dict(items=[dict(id=i, **json.loads(r)) for i, r in rows[:50]],
                            nextOffset=offset+50 if len(rows)>50 else None)
        if operation in ("change-review-preview", "change-review", "change-apply-preview", "change-apply"):
            p = db.execute("SELECT impactDigest FROM progress WHERE plan=?", (pid,)).fetchone()
            if not p or not p[0]:
                raise ValueError("impact analysis incomplete")
            author = db.execute("SELECT actor FROM events WHERE plan=? AND kind='DISCOVERED' LIMIT 1", (pid,)).fetchone()[0]
            if operation.startswith("change-review"):
                if state != "REVIEW_PENDING" or actor == author:
                    raise ValueError("independent reviewer required")
                token = digest([pid, p[0], actor, reason, "REVIEW"])
                if operation.endswith("preview"):
                    return dict(previewDigest=token, impactDigest=p[0], **summary(db, pid))
                if payload.get("previewDigest") != token:
                    raise ValueError("review changed")
                db.execute("INSERT OR REPLACE INTO reviews VALUES (?,?,?,?,?)", (pid, actor, reason, token, time.time()))
                db.execute("UPDATE plans SET state='APPROVED' WHERE id=?", (pid,))
                event(db, pid, "APPROVED", actor, reason)
                return dict(state="APPROVED")
            if state != "APPROVED" or not db.execute("SELECT 1 FROM reviews WHERE plan=?", (pid,)).fetchone():
                raise ValueError("approved plan required")
            token = digest([pid, p[0], actor, reason, "APPLY"])
            if operation.endswith("preview"):
                return dict(previewDigest=token, impactDigest=p[0])
            if payload.get("previewDigest") != token:
                raise ValueError("apply preview changed")
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("UPDATE plans SET state='APPLIED' WHERE id=?", (pid,))
                # A rebuilt plan replaces only the same revision pair after its own approval.
                db.execute("""UPDATE plans SET state='SUPERSEDED' WHERE id!=? AND binding=?
                    AND json_extract(body,'$.version')='SEC028-1'
                    AND json_extract(body,'$.oldStamp')=? AND json_extract(body,'$.newStamp')=?
                    AND json_extract(body,'$.oldGraph') IS json_extract(?,'$.oldGraph')
                    AND json_extract(body,'$.newGraph') IS json_extract(?,'$.newGraph')
                    AND state IN ('APPLIED','APPROVED','REVIEW_PENDING','IMPACT_ANALYSIS')""",
                    (pid, scope_binding(scope), body["oldStamp"], body["newStamp"], canonical(body), canonical(body)))
                event(db, pid, "APPLIED", actor, reason)
                db.commit()
            except BaseException:
                db.rollback()
                raise
            return dict(state="APPLIED", pending=db.execute(
                "SELECT COUNT(*) FROM impacts WHERE plan=? AND state='PENDING'", (pid,)).fetchone()[0])
        if operation == "change-impact-page":
            offset = payload.get("offset", 0)
            if type(offset) is not int or offset < 0:
                raise ValueError("invalid offset")
            classification, impact_state = payload.get("classification"), payload.get("state")
            if classification not in (None, "DIRECT_CHANGED", "INDIRECT_IMPACT", "POTENTIAL_IMPACT", "UNCHANGED_PROVEN", "UNRESOLVED") or \
                    impact_state not in (None, "PENDING", "RESOLVED", "SUPERSEDED"):
                raise ValueError("invalid impact filter")
            rows = db.execute("""SELECT id,body,state FROM impacts WHERE plan=?
                AND (? IS NULL OR json_extract(body,'$.classification')=?) AND (? IS NULL OR state=?)
                ORDER BY id LIMIT 51 OFFSET ?""", (pid, classification, classification, impact_state, impact_state, offset)).fetchall()
            return dict(items=[dict(id=i, state=s, **json.loads(b)) for i, b, s in rows[:50]],
                        nextOffset=offset+50 if len(rows)>50 else None)
        if operation == "change-resolution-page":
            target, offset = payload.get("targetRef"), payload.get("offset", 0)
            if not isinstance(target, str) or type(offset) is not int or offset < 0:
                raise ValueError("invalid resolution page")
            rows = db.execute("""SELECT id,body,author,reviewer FROM resolutions WHERE plan=?
                AND json_extract(body,'$.targetRef')=? ORDER BY id LIMIT 51 OFFSET ?""", (pid, target, offset)).fetchall()
            return dict(items=[dict(id=i, resolution=json.loads(b), author=a, reviewer=r) for i,b,a,r in rows[:50]],
                        nextOffset=offset+50 if len(rows)>50 else None)
        if operation == "change-resolve":
            if state != "APPLIED":
                raise ValueError("applied plan required")
            target = payload.get("targetRef")
            row = db.execute("SELECT body,state FROM impacts WHERE plan=? AND id=?", (pid, target)).fetchone()
            entry = next((e for e in scope["entries"] if e["entryId"] == target), None)
            if not row or row[1] != "PENDING" or not entry or entry.get("processingState") != "COMPLETE" or \
                entry.get("reviewState") != "APPROVED" or not entry.get("inputDigest") or \
                entry.get("resultInputDigest") != entry["inputDigest"] or \
                not entry.get("attemptRefs") or \
                (entry.get("contextDigest") and entry.get("resultContextDigest") != entry["contextDigest"]):
                raise ValueError("current independently approved entry required")
            db.execute("BEGIN IMMEDIATE")
            try:
                updated = db.execute("UPDATE impacts SET state='RESOLVED' WHERE plan=? AND id=? AND state='PENDING'",
                                     (pid, target)).rowcount
                if updated != 1:
                    raise ValueError("impact changed")
                db.execute("DELETE FROM requeue_cache WHERE plan=?", (pid,))
                event(db, pid, "RESOLVED:" + target, actor, reason)
                db.commit()
            except BaseException:
                db.rollback()
                raise
            return dict(targetRef=target, state="RESOLVED")
        if operation in ("change-resolution-preview", "change-resolution-save", "change-resolution-review-preview",
                         "change-resolution-review"):
            if state != "APPLIED":
                raise ValueError("applied plan required")
            target = payload.get("targetRef")
            row = db.execute("SELECT body,state FROM impacts WHERE plan=? AND id=?", (pid, target)).fetchone()
            if not row or row[1] != "PENDING":
                raise ValueError("pending impact required")
            if operation in ("change-resolution-preview", "change-resolution-save"):
                from combination_workbench import bound_evidence
                evidence = bound_evidence(root, scope, payload.get("evidence", []))
                decision = payload.get("decision")
                if not evidence or decision not in ("REANALYZED", "SUPERSEDED", "NO_IMPACT_REVIEWED"):
                    raise ValueError("current evidence and review decision required")
                resolution = dict(targetRef=target, decision=decision, evidenceRefs=sorted(evidence), reason=reason,
                                  evidenceDetails=[evidence[k] for k in sorted(evidence)])
                rid = digest([pid, resolution, actor])
                token = digest([rid, actor, "PROPOSE"])
                if operation.endswith("preview"):
                    return dict(resolutionId=rid, previewDigest=token, resolution=resolution)
                if payload.get("previewDigest") != token:
                    raise ValueError("resolution preview changed")
                db.execute("INSERT OR IGNORE INTO resolutions VALUES (?,?,?,?,NULL)", (pid, rid, canonical(resolution), actor))
                event(db, pid, "RESOLUTION_PROPOSED", actor, reason)
                return dict(resolutionId=rid)
            rid = payload.get("resolutionId")
            proposal = db.execute("SELECT body,author,reviewer FROM resolutions WHERE plan=? AND id=?", (pid, rid)).fetchone()
            if not proposal or proposal[1] == actor or proposal[2]:
                raise ValueError("independent resolution reviewer required")
            resolution = json.loads(proposal[0])
            if resolution["targetRef"] != target or digest([pid, resolution, proposal[1]]) != rid:
                raise ValueError("resolution mismatch")
            from combination_workbench import bound_evidence
            details = resolution.get("evidenceDetails")
            if not details:
                raise ValueError("resolution evidence must be proposed again")
            current_evidence = bound_evidence(root, scope, details)
            if [current_evidence[k] for k in sorted(current_evidence)] != details:
                raise ValueError("resolution evidence changed")
            token = digest([pid, rid, actor, reason, "REVIEW"])
            if operation.endswith("preview"):
                return dict(previewDigest=token, resolution=resolution)
            if payload.get("previewDigest") != token:
                raise ValueError("resolution review changed")
            db.execute("BEGIN IMMEDIATE")
            try:
                reviewed = db.execute("UPDATE resolutions SET reviewer=? WHERE plan=? AND id=? AND reviewer IS NULL",
                                      (actor, pid, rid)).rowcount
                resolved = db.execute("UPDATE impacts SET state='RESOLVED' WHERE plan=? AND id=? AND state='PENDING'",
                                      (pid, target)).rowcount
                if reviewed != 1 or resolved != 1:
                    raise ValueError("impact or resolution changed")
                db.execute("DELETE FROM requeue_cache WHERE plan=?", (pid,))
                event(db, pid, "RESOLUTION_APPROVED", actor, reason)
                db.commit()
            except BaseException:
                db.rollback()
                raise
            return dict(state="RESOLVED", resolutionId=rid)
        raise ValueError("unknown change operation")
    finally:
        db.close()


def completion_blockers(root, scope):
    path = check_relative_path(root, ".sael/coverage/changes.sqlite3")
    if not path.exists():
        return []
    db = readonly(root, "changes.sqlite3")
    try:
        out = []
        for pid, raw in db.execute("SELECT id,body FROM plans WHERE binding=? AND state='APPLIED'", (scope_binding(scope),)):
            body = json.loads(raw)
            count = db.execute("SELECT COUNT(*) FROM impacts WHERE plan=? AND state='PENDING'", (pid,)).fetchone()[0]
            out.append(dict(planId=pid, pending=count, sourceMatches=body["newStamp"] == stamp(scope)))
        return out
    finally:
        db.close()
