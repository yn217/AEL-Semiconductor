"""Inspect supplied GUI acceptance evidence or inventory static viewer controls."""
import argparse
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
import gui_acceptance_gate as gate
import gui_obligation_ledger
import gui_migration_ledger as migration
import usability_eval as usability
from tools.gui_contrast_audit import audit as audit_contrast
from tools.gui_evidence_verify import verify_run_evidence


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("button", "select", "input", "a") and a.get("id"):
            self.items.append(dict(legacyId=a["id"], tag=tag, label=a.get("aria-label") or a.get("title"),
                                   mappingKind="UNKNOWN", status="INVENTORIED"))


def inventory():
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    html = subprocess.check_output(["git", "show", "HEAD:viewer/app/index.html"], cwd=ROOT)
    parser = Controls()
    parser.feed(html.decode("utf-8-sig"))
    return dict(commitSha=sha, source="viewer/app/index.html", sourceDigest=hashlib.sha256(html).hexdigest(),
                scope="static controls with IDs only", controls=parser.items,
                unknown="Dynamic controls, handlers, shortcuts and behavior require separate inventory.")


def report(data, evidence_root=None):
    obligations, runs = data.get("obligations", []), data.get("runs", [])
    problems = []
    if not data.get("commitSha"): problems.append("commitSha required")
    if not obligations: problems.append("acceptance obligations required")
    ids = set()
    for o in obligations:
        problems.extend(gate.validate_obligation(o))
        if o.get("obligationId") in ids: problems.append("duplicate obligation")
        ids.add(o.get("obligationId"))
    for r in runs:
        problems.extend(gate.validate_manifest(r))
        if r.get("commitSha") != data.get("commitSha"): problems.append("run commit mismatch")
        if not set(r.get("obligationIds") or []) <= ids: problems.append("unknown run obligation")
    if problems: return dict(status="BLOCKED", problems=problems)
    evidence = None
    if evidence_root is not None and "guiGatePolicy" not in data:
        try:
            evidence = verify_run_evidence(runs, evidence_root)
        except (OSError, ValueError) as exc:
            evidence = dict(status="BLOCKED", error=type(exc).__name__)
        if evidence["status"] != "VERIFIED":
            problems.append("local evidence verification failed")
    cov = gate.coverage(obligations, runs, data.get("approvals", []), provisional=data.get("provisional", True))
    migration_result = None
    behavior_result = None
    if "migration" in data:
        try:
            migration_result = migration.summarize(data["migration"], data.get("legacyUniverse"))
            if "mappingGroups" in data:
                migration.validate_mapping_groups(data["migration"], data["mappingGroups"])
                migration_result["mappingGroupsValidated"] = True
            if not migration_result["complete"]:
                problems.append("migration: legacy universe or verification incomplete")
        except (ValueError, TypeError, KeyError) as e:
            problems.append("migration: " + str(e))
    if "behaviorInventories" in data:
        try:
            inventories = data["behaviorInventories"]
            behavior_result = migration.compare_behavior_contracts(inventories["before"], inventories["after"], data["migration"])
            if not behavior_result["complete"]:
                problems.append("migration: behavior compatibility unverified")
        except (ValueError, TypeError, KeyError) as e:
            problems.append("behavior inventory: " + str(e))
    elif data.get("requireBehaviorInventory"):
        problems.append("behavior inventory required")
    rollback_result = None
    preview_result = None
    if 'dataMigrationPreview' in data:
        try:
            preview = data['dataMigrationPreview']
            preview_result = migration.evaluate_data_preview(preview['before'], preview['after'])
            if preview_result['status'] == 'BLOCKED':
                problems.append('migration: data preview preservation failed')
        except (ValueError, TypeError, KeyError) as exc:
            problems.append('data migration preview: ' + str(exc))
    flag_results = []
    if 'flagContracts' in data:
        try:
            now = datetime.now(timezone.utc)
            flag_results = [migration.evaluate_flag_contract(flag, now) for flag in data['flagContracts']]
            if any(r['status'] == 'BLOCKED' for r in flag_results):
                problems.append('migration: flag contract incomplete')
        except (TypeError, AttributeError) as exc:
            problems.append('flag contract: ' + str(exc))
    if "rollback" in data:
        try:
            rollback_result = migration.evaluate_rollback(data["rollback"])
            if rollback_result["status"] == "BLOCKED":
                problems.append("rollback: evidence incomplete")
        except (ValueError, TypeError, AttributeError) as e:
            problems.append("rollback: " + str(e))
    tasks = data.get("tasks", [])
    task_errors = [dict(id=t.get("id"), errors=usability.validate_task(t)) for t in tasks]
    task_errors = [x for x in task_errors if x["errors"]]
    gui_gates = None
    if "guiGatePolicy" in data:
        try:
            baseline = data["guiGateBaseline"]
            if baseline.get("commitSha") != data.get("commitSha"):
                raise ValueError("GUI gate baseline commit mismatch")
            gui_gates = gate.evaluate_gui_gates(obligations, runs, data.get("approvals", []),
                data["guiGatePolicy"], baseline, data.get("humanGateReviews", []),
                provisional=data.get("provisional", True), evidence_root=evidence_root,
                test_inventory=data.get("testInventoryComparison"))
            evidence = gui_gates.pop("evidenceReport", None)
            if evidence is not None and evidence["status"] != "VERIFIED":
                problems.append("local evidence verification failed")
        except (KeyError, TypeError, ValueError) as exc:
            problems.append("GUI gates: " + str(exc))
    usability_result = None
    if tasks and not task_errors:
        try:
            usability_result = usability.aggregate(tasks, data.get("attempts", []), data.get("assignedTasks"))
        except (KeyError, TypeError, ValueError) as exc:
            problems.append("Usability assignments: " + str(exc))
    if "pairedObservations" in data:
        try:
            rows = data["pairedObservations"]
            if not isinstance(rows, list) or not rows or task_errors:
                raise ValueError("Valid tasks and nonempty observations required")
            task_ids = {t["id"] for t in tasks}
            if any(not isinstance(row, dict) or row.get("taskId") not in task_ids for row in rows):
                raise ValueError("Unknown comparison task")
            if usability_result is None:
                raise ValueError("Valid usability tasks required")
            usability_result["pairedComparison"] = usability.paired_comparison(rows)
        except (KeyError, TypeError, ValueError) as exc:
            problems.append("Usability paired observations: " + str(exc))
    return dict(status="BLOCKED" if problems or task_errors or not cov["closable"] or
                (gui_gates is not None and gui_gates["status"] != "PASS") else "REQUIRES_EVIDENCE_REVIEW",
                problems=problems, migration=migration_result, flagContracts=flag_results, dataMigrationPreview=preview_result,
                behaviorCompatibility=behavior_result, rollback=rollback_result,
                coverage=cov, criticalBlockers=gate.gate_blockers(obligations, cov),
                guiGates=gui_gates, localEvidence=evidence,
                usability=usability_result,
                taskErrors=task_errors,
                note="Evidence digests and human approval identities require independent verification.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("inventory")
    sub.add_parser("obligations")
    sub.add_parser("contrast")
    report_parser = sub.add_parser("report")
    report_parser.add_argument("manifest", type=Path)
    report_parser.add_argument("--evidence-root", type=Path)
    compare = sub.add_parser("compare-inventory")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    compare.add_argument("ledger", type=Path)
    args = p.parse_args()
    if args.command == "inventory":
        result = inventory()
    elif args.command == "obligations":
        ledger = gui_obligation_ledger.load()
        result = dict(status="PROVISIONAL", count=len(ledger["obligations"]),
                      unreviewed=ledger["unreviewed"], sourceRevisions=ledger["sourceRevisions"])
    elif args.command == "contrast":
        result = audit_contrast((ROOT / "viewer/styles/style.css").read_text(encoding="utf-8-sig"))
    elif args.command == "compare-inventory":
        def load(path): return json.loads(path.read_text(encoding="utf-8-sig"))
        result = migration.compare_inventories(load(args.before), load(args.after), load(args.ledger))
    else:
        result = report(json.loads(args.manifest.read_text(encoding="utf-8-sig")), args.evidence_root)
    print(json.dumps(result, ensure_ascii=False, indent=2))
