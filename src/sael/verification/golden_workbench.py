"""SEC-030 synthetic candidates, blind annotation and independent adjudication."""

from sael.project.resources import RESOURCE_ROOT
import hashlib
import getpass
import json
import sqlite3
import time
from collections import Counter
from pathlib import Path

from ai_task_planner import canonical, digest
from golden_fixtures import CASES
from security_confidentiality import check_relative_path

VERSION = "GOLD-CANDIDATE-1"


def db_open(root):
    rel = ".sael/coverage/golden.sqlite3"
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, rel + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS drafts(id TEXT PRIMARY KEY,body TEXT,author TEXT,annotator TEXT,
        annotation TEXT,reviewer TEXT,decision TEXT);
      CREATE TABLE IF NOT EXISTS events(id TEXT,kind TEXT,actor TEXT,reason TEXT,at REAL);
    """)
    return db


def human(actor):
    return isinstance(actor, str) and bool(actor.strip()) and actor.lower() != "ai" and not actor.lower().startswith("ai:")


def event(db, ident, kind, actor, reason):
    db.execute("INSERT INTO events VALUES (?,?,?,?,?)", (ident, kind, actor, reason, time.time()))


def get(db, ident):
    row = db.execute("SELECT body,author,annotator,annotation,reviewer,decision FROM drafts WHERE id=?", (ident,)).fetchone()
    if not row or digest(json.loads(row[0])) != ident:
        raise ValueError("golden draft unavailable or changed")
    return dict(body=json.loads(row[0]), author=row[1], annotator=row[2],
                annotation=json.loads(row[3]) if row[3] else None, reviewer=row[4],
                decision=json.loads(row[5]) if row[5] else None)


def validate(root, body):
    import jsonschema
    schema = json.loads((RESOURCE_ROOT / "contracts" / "schemas" / "golden-dataset-v1.schema.json").read_text(encoding="utf8"))
    jsonschema.Draft202012Validator(schema).validate(body)
    ids, series = set(), {}
    if not body["cases"] or len({c["partition"] for c in body["cases"]}) != 1:
        raise ValueError("one partition per manifest required")
    for case in body["cases"]:
        if case["caseId"] in ids:
            raise ValueError("duplicate case")
        ids.add(case["caseId"])
        prior = series.setdefault(case["seriesId"], case["partition"])
        if prior != case["partition"]:
            raise ValueError("series split leakage")
        if case["license"].get("permission") not in ("LOCAL_SYNTHETIC", "LOCAL_RESTRICTED"):
            raise ValueError("source permission requires separate review")
        path = check_relative_path(root, case["source"]["path"])
        h = hashlib.sha256()
        with path.open("rb") as f:
            for block in iter(lambda: f.read(1024*1024), b""):
                h.update(block)
        if h.hexdigest() != case["source"]["sha256"]:
            raise ValueError("source changed")
        objects = case["objects"]
        if len({o["id"] for o in objects}) != len(objects):
            raise ValueError("duplicate golden object")
    return body


def generate(root, partition="DEV"):
    if partition != "DEV":
        raise ValueError("repository fixtures are public development data")
    cases = []
    base = ".sael-workbench/golden/" + VERSION
    for ip, variants in CASES.items():
        for category, text, requirements in variants:
            cid = ip.upper() + "-" + category
            path = base + "/public/" + cid + ".md"
            source = ("# 合成仕様 " + cid + "\n\n" + text + "\n").encode("utf8")
            target = check_relative_path(root, path)
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                if target.read_bytes() != source:
                    raise ValueError("generated source already differs")
            else:
                with target.open("xb") as f:
                    f.write(source)
            sh = hashlib.sha256(source).hexdigest()
            evidence = [dict(documentId=cid, locator="line:3", quote=text, sha256=sh)]
            objects = [dict(id=cid + "-DOC", kind="SOURCE_DOCUMENT", label="EXPLICIT", evidence=evidence),
                       dict(id=cid + "-INV", kind="SOURCE_INVENTORY", label="EXPLICIT", evidence=evidence)]
            objects += [dict(id=f"{cid}-R{i}", kind="ATOMIC_REQUIREMENT", label="EXPLICIT",
                             statement=r, evidence=evidence) for i, r in enumerate(requirements, 1)]
            if category in ("GAP", "CONFLICT"):
                objects.append(dict(id=cid + "-F", kind="GAP" if category == "GAP" else "CONFLICT",
                    label=category, evidence=evidence, statement=text))
            cases.append(dict(caseId=cid, seriesId=ip.upper() + "-SYNTHETIC",
                ip=ip, difficulty=["L1" if category == "NORMAL" else "L3" if category == "EXCEPTION" else "L7"],
                partition=partition, source=dict(path=path, sha256=sh),
                license=dict(id="PROJECT-SYNTHETIC", permission="LOCAL_SYNTHETIC"), objects=objects,
                assumptions=["合成仕様の明示文だけを採点対象とする"], reviewState="DRAFT"))
    return validate(root, dict(revision=VERSION + "-" + partition, generator=VERSION,
                               cases=cases, reviewState="DRAFT"))


def annotation_diff(body, annotation):
    if not isinstance(annotation, dict) or set(annotation) != {c["caseId"] for c in body["cases"]}:
        raise ValueError("independent annotation required for every case")
    differences = []
    for c in body["cases"]:
        notes = annotation[c["caseId"]]
        if not isinstance(notes, list) or any(not isinstance(n, str) or not n for n in notes):
            raise ValueError("annotation must contain independently extracted statements")
        gold = [o["statement"] for o in c["objects"] if o["kind"] == "ATOMIC_REQUIREMENT"]
        if sorted(notes) != sorted(gold):
            differences.append(c["caseId"])
    return sorted(differences)


def difference_items(body, annotation):
    """Identify individual additions and removals, including repeated statements."""
    annotation_diff(body, annotation)
    items = []
    for case in body["cases"]:
        cid = case["caseId"]
        candidate = Counter(o["statement"] for o in case["objects"] if o["kind"] == "ATOMIC_REQUIREMENT")
        independent = Counter(annotation[cid])
        for side, delta in (("CANDIDATE_ONLY", candidate - independent),
                            ("ANNOTATION_ONLY", independent - candidate)):
            for statement, count in sorted(delta.items()):
                for occurrence in range(count):
                    ident = digest([cid, side, statement, occurrence])
                    items.append(dict(id=ident, caseId=cid, side=side, statement=statement))
    return items


def reconciled_objects(case, items, decisions):
    """Apply independently reviewed differences without modifying the draft."""
    objects = [dict(o) for o in case["objects"]]
    for item in items:
        if item["caseId"] != case["caseId"] or decisions.get(item["id"], {}).get("decision") != "ACCEPT_ANNOTATION":
            continue
        if item["side"] == "CANDIDATE_ONLY":
            idx = next(i for i, o in enumerate(objects) if o["kind"] == "ATOMIC_REQUIREMENT"
                       and o.get("statement") == item["statement"])
            objects.pop(idx)
        else:
            evidence = decisions[item["id"]]["evidence"]
            objects.append(dict(id=case["caseId"] + "-ADJ-" + item["id"], kind="ATOMIC_REQUIREMENT",
                                statement=item["statement"], evidence=evidence))
    return objects


def authorize(root, body):
    if not any(c["partition"] == "HOLDOUT" for c in body["cases"]):
        return
    config = check_relative_path(root, ".sael/coverage/golden-access.json")
    if not config.is_file():
        raise PermissionError("holdout administrator configuration required")
    admins = json.loads(config.read_text(encoding="utf8")).get("datasetAdmins", [])
    if getpass.getuser() not in admins:
        raise PermissionError("holdout administrator access required")
    for c in body["cases"]:
        if c["partition"] == "HOLDOUT" and not c["source"]["path"].replace("\\", "/").startswith(".sael-workbench/golden-private/"):
            raise ValueError("holdout sources must be in the restricted workspace directory")


def check_splits(db, body):
    current = {c["seriesId"]: c["partition"] for c in body["cases"]}
    hashes = {c["source"]["sha256"]: c["partition"] for c in body["cases"]}
    for raw, in db.execute("SELECT body FROM drafts"):
        for c in json.loads(raw)["cases"]:
            if (c["seriesId"] in current and current[c["seriesId"]] != c["partition"]) or \
                    (c["source"]["sha256"] in hashes and hashes[c["source"]["sha256"]] != c["partition"]):
                raise ValueError("document family or source crosses partitions")


def action(root, operation, actor, reason, payload):
    if not human(actor) or not reason:
        raise ValueError("human actor and reason required")
    db = db_open(root)
    try:
        if operation == "golden-fifo-oracle":
            from golden_oracle import fifo, fifo_table
            if payload.get("table"):
                return dict(rows=fifo_table())
            inputs = payload.get("inputs") or {}
            output = payload.get("output")
            if output not in ("wr_accept", "wr_ptr_next") or any(type(v) is not int or v not in (0, 1)
                    for v in inputs.values()):
                raise ValueError("invalid synthetic oracle input")
            return fifo(inputs, output)
        if operation == "golden-scale-fixture":
            from golden_scale_fixture import generate as scale
            return scale(root, payload.get("pages"), payload.get("seed", 1))
        if operation in ("golden-generate", "golden-import"):
            if operation == "golden-generate":
                body = generate(root, payload.get("partition", "DEV"))
            else:
                path = check_relative_path(root, payload.get("path"))
                if not path.is_file() or path.stat().st_size > 32*1024*1024:
                    raise ValueError("bounded local manifest required")
                body = validate(root, json.loads(path.read_text(encoding="utf8")))
                if body["reviewState"] != "DRAFT" or any(c["reviewState"] != "DRAFT" for c in body["cases"]):
                    raise ValueError("import must be a draft")
            authorize(root, body)
            check_splits(db, body)
            ident = digest(body)
            db.execute("INSERT OR IGNORE INTO drafts VALUES (?,?,?,NULL,NULL,NULL,NULL)", (ident, canonical(body), actor))
            event(db, ident, "GENERATED", actor, reason)
            return dict(draftId=ident, cases=len(body["cases"]), state="DRAFT")
        if operation == "golden-history":
            rows = []
            for i, a, b, c, raw in db.execute("SELECT id,author,annotator,reviewer,body FROM drafts ORDER BY rowid DESC LIMIT 100"):
                try:
                    authorize(root, json.loads(raw))
                except PermissionError:
                    continue
                rows.append(dict(id=i, author=a, annotator=b, reviewer=c))
            return dict(drafts=rows)
        ident = payload.get("draftId")
        draft = get(db, ident)
        authorize(root, draft["body"])
        if any(c["partition"] == "HOLDOUT" for c in draft["body"]["cases"]):
            event(db, ident, "HOLDOUT_ACCESS", actor, reason)
        body = validate(root, draft["body"])
        if operation == "golden-blind-package":
            if actor == draft["author"] or draft["annotator"]:
                raise ValueError("independent annotator required")
            event(db, ident, "BLIND_PACKAGE", actor, reason)
            return dict(draftId=ident, cases=[dict(caseId=c["caseId"], source=c["source"]) for c in body["cases"]],
                        goldIncluded=False, externalTransmission=False)
        if operation == "golden-detail":
            if actor != draft["author"] and (not draft["annotator"] or
                    (actor == draft["annotator"] and not draft["reviewer"])):
                raise ValueError("gold remains blind until adjudication")
            case = next((c for c in body["cases"] if c["caseId"] == payload.get("caseId")), None)
            if not case:
                raise ValueError("case unavailable")
            path = check_relative_path(root, case["source"]["path"])
            source_text = None
            if path.suffix.lower() in (".md", ".txt"):
                with path.open("r", encoding="utf8") as f:
                    source_text = f.read(100000)
            event(db, ident, "GOLD_VIEW", actor, reason)
            return dict(case=case, sourceText=source_text, annotation=(draft["annotation"] or {}).get(case["caseId"]),
                        decision=(draft["decision"] or {}).get("decisions", {}).get(case["caseId"]))
        if operation in ("golden-annotation-preview", "golden-annotation"):
            if actor == draft["author"] or draft["annotator"]:
                raise ValueError("independent first annotation required")
            if not db.execute("SELECT 1 FROM events WHERE id=? AND kind='BLIND_PACKAGE' AND actor=?",
                              (ident, actor)).fetchone():
                raise ValueError("blind package required before annotation")
            annotation = payload.get("annotation")
            differences = annotation_diff(body, annotation)
            token = digest([ident, actor, reason, annotation, "ANNOTATE"])
            if operation.endswith("preview"):
                return dict(previewDigest=token, annotationCases=len(annotation))
            if payload.get("previewDigest") != token:
                raise ValueError("annotation preview changed")
            db.execute("UPDATE drafts SET annotator=?,annotation=? WHERE id=? AND annotator IS NULL",
                       (actor, canonical(annotation), ident))
            event(db, ident, "ANNOTATED", actor, reason)
            return dict(state="REVIEW_PENDING", differences=differences,
                        differenceItems=difference_items(body, annotation))
        if operation in ("golden-review-preview", "golden-review"):
            if not draft["annotator"] or actor in (draft["author"], draft["annotator"]) or draft["reviewer"]:
                raise ValueError("independent final adjudicator required")
            diffs = annotation_diff(body, draft["annotation"])
            items = difference_items(body, draft["annotation"])
            decisions = payload.get("decisions") or {}
            if operation.endswith("preview") and "decisions" not in payload:
                return dict(differences=diffs, differenceItems=items, reviewRequired=True)
            if not isinstance(decisions, dict) or set(decisions) != {i["id"] for i in items} or any(not isinstance(d, dict) or
                    d.get("decision") not in ("ACCEPT_CANDIDATE", "ACCEPT_ANNOTATION", "UNRESOLVED") or not d.get("evidence")
                    for d in decisions.values()):
                raise ValueError("each disagreement needs an evidence-backed decision")
            token = digest([ident, draft["annotation"], decisions, actor, reason, "ADJUDICATE"])
            if operation.endswith("preview"):
                return dict(previewDigest=token, differences=diffs, differenceItems=items)
            if payload.get("previewDigest") != token:
                raise ValueError("adjudication preview changed")
            state = "UNRESOLVED" if any(d["decision"] == "UNRESOLVED" for d in decisions.values()) else "APPROVED"
            db.execute("UPDATE drafts SET reviewer=?,decision=? WHERE id=?", (actor, canonical(dict(state=state,
                decisions=decisions)), ident))
            event(db, ident, state, actor, reason)
            return dict(state=state)
        if operation == "golden-export":
            if not draft["decision"] or draft["decision"]["state"] != "APPROVED":
                raise ValueError("approved gold required")
            docs, atoms = [], []
            items = difference_items(body, draft["annotation"])
            decisions = draft["decision"]["decisions"]
            for c in body["cases"]:
                docs.append(dict(id=c["caseId"], seriesId=c["seriesId"], **c["source"]))
                for obj in reconciled_objects(c, items, decisions):
                    if obj["kind"] == "ATOMIC_REQUIREMENT":
                        atoms.append(dict(id=obj["id"], documentId=c["caseId"], evidence=obj["evidence"],
                            features=dict(statement=obj["statement"]), ip=c["ip"], difficulty=c["difficulty"][0]))
            obligations = {kind.lower(): [dict(id=o["id"], evidence=o["evidence"]) for c in body["cases"]
                for o in c["objects"] if o["kind"] == kind] for kind in ("GAP", "CONFLICT")}
            return dict(dataset=dict(revision=ident, partition=body["cases"][0]["partition"], documents=docs,
                                     atoms=atoms, obligations=obligations),
                        provenance=dict(draftId=ident, author=draft["author"], annotator=draft["annotator"],
                                        reviewer=draft["reviewer"]))
        raise ValueError("unknown golden operation")
    finally:
        db.close()
