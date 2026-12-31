from pathlib import Path
import json
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from contextlib import closing
from copy import deepcopy
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from combination_skeletons import _progress, compare_run, explore, inspect_run, register_page, work_run
from exploration_status import completion
import exploration_queue as queue
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_combination_catalog import fixture
import model_loader

ROOT = Path(__file__).resolve().parents[2]


class CombinationSkeletonTests(unittest.TestCase):
    def test_recover_expired_paused_worker_through_product_entry(self):
        model, entries, _, _ = fixture()
        model.config = {'projectId': 'P'}
        ops = ['OP-RD', 'OP-WR']
        t0, t1, expired = '2026-01-01T00:00:00Z', '2026-01-01T00:00:01Z', '2026-01-01T00:02:00Z'
        with closing(queue.open_queue(':memory:')) as conn:
            register_page(model, entries, 'ordered_pair', ops, conn, 'R', 4)
            def work(request, action, params, now):
                return work_run(model, entries, 'ordered_pair', ops, conn, 'R', request, action, params, now)
            lease = work('acquire', 'acquire', dict(token='old', leaseSeconds=60), t0)['response']['item']
            self.assertEqual(work('pause', 'pause', {}, t1)['response']['state'], 'pausing')
            recovered = work('recover', 'recover', {}, expired)
            self.assertEqual(recovered['response']['recovered'], 1)
            self.assertEqual(work('recover', 'recover', {}, expired)['response'], recovered['response'])
            with self.assertRaises(queue.QueueError):
                work('late', 'commit', dict(targetKey=lease['targetKey'], token='old', status='proposed', output='{}'), expired)
            self.assertEqual(work('resume', 'resume', {}, expired)['response']['state'], 'running')
            new = work('new', 'acquire', dict(token='new', leaseSeconds=60), expired)['response']['item']
            self.assertEqual(new['targetKey'], lease['targetKey'])
            self.assertEqual(new['attempt'], 2)

    def test_finalize_rejects_non_boolean_budget_flag(self):
        from sael.core.exploration_queue import QueueError, finalize
        for value in ("false", 0, 1, None):
            with self.subTest(value=value):
                with self.assertRaisesRegex(QueueError, "boolean"):
                    work_run(None, None, None, None, None, "R", "request", "finalize",
                             {"budgetStopped": value})
                with self.assertRaisesRegex(QueueError, "boolean"):
                    finalize(None, "R", "2026-01-01T00:00:00Z", value)

    def test_progress_aggregates_statuses_without_loading_candidate_ids(self):
        statuses = ['queued', 'running', 'proposed', 'needs_review', 'reviewed',
                    'blocked', 'failed', 'canceled', 'stale', 'proposed']
        now = '2026-01-01T00:00:00Z'
        with closing(queue.open_queue()) as conn:
            queue.create_run(conn, dict(runId='R', projectId='P', snapshotId='S', profileId='F',
                planId='PL', planRevision=1, inputDigest='d', total=str(len(statuses))), now)
            queue.save_page(conn, 'R', '0', [(str(i), 'T'+str(i)) for i in range(len(statuses))],
                            str(len(statuses)), True, now)
            for i, status in enumerate(statuses):
                conn.execute('UPDATE exploration_item SET status=?,evaluation_status=?,attempts=?,lease_token=?,lease_until=? '
                             'WHERE run_id=? AND ordinal=?', (status, 'unknown' if i == 9 else 'valid', int(i > 0),
                             'lease' if status == 'running' else None, now if status == 'running' else None, 'R', str(i)))
            queries = []
            conn.set_trace_callback(queries.append)
            result = _progress(conn, 'R')
            conn.set_trace_callback(None)
            effective = {str(i): ('unknown' if i == 9 else status) for i, status in enumerate(statuses)}
            expected = completion(len(statuses), len(statuses), True, effective,
                                  budget_stopped=result['budgetExhausted'])
            self.assertEqual(result['completion'], dict(expected, cursor=str(len(statuses))))
            self.assertEqual(result['started'], 9)
            self.assertFalse(any('SELECT target_key' in sql for sql in queries))
            self.assertEqual(sum('FROM exploration_item' in sql for sql in queries), 1)
            # A second run uses the run index and must not affect this result.
            queue.create_run(conn, dict(runId='R2', projectId='P', snapshotId='S', profileId='F',
                planId='PL2', planRevision=1, inputDigest='e', total='1'), now)
            queue.save_page(conn, 'R2', '0', [('0', 'OTHER')], '1', True, now)
            self.assertEqual(_progress(conn, 'R'), result)
            self.assertEqual(_progress(conn, 'R2')['completion']['evaluated'], 0)

    def test_compare_current_preserves_frozen_work_and_reports_stale(self):
        model, entries, _, _ = fixture()
        model.config = {'projectId': 'P'}
        with closing(queue.open_queue()) as conn:
            register_page(model, entries, 'ordered_pair', ['OP-RD', 'OP-WR'], conn, 'R', 2)
            same = compare_run(model, entries, 'ordered_pair', ['OP-RD', 'OP-WR'], conn, 'R', size=1)
            self.assertFalse(same['inputsChanged'])
            model.snapshot_id = 'changed'
            changed = compare_run(model, entries, 'ordered_pair', ['OP-RD', 'OP-WR'], conn, 'R', size=1)
            self.assertTrue(changed['inputsChanged'])
            self.assertEqual(changed['items'][0]['status'], 'stale')
            self.assertEqual(changed['next'], '1')
            self.assertEqual(conn.execute('SELECT state FROM exploration_run').fetchone()[0], 'running')
            self.assertEqual(conn.execute('SELECT status FROM exploration_item LIMIT 1').fetchone()[0], 'queued')

    def test_work_rejects_changed_snapshot_and_conflicting_commit_recovery(self):
        model, entries, _, _ = fixture()
        model.config = {"projectId": "P"}
        now = "2026-01-01T00:00:00Z"
        with closing(queue.open_queue()) as conn:
            register_page(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R", 2)
            lease = work_run(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R", "a1", "acquire", dict(token="t1", leaseSeconds=60), now)["response"]["item"]
            payload = dict(targetKey=lease["targetKey"], token="t1", status="proposed", output='{"x":1}')
            work_run(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R", "c1", "commit", payload, now)
            work_run(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R", "c2", "commit", payload, now)  # lost receipt, same effect
            with self.assertRaises(queue.QueueError):
                work_run(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R", "c3", "commit", dict(payload, output='{"x":2}'), now)
            original_snapshot = model.snapshot_id
            model.snapshot_id = "changed"
            with self.assertRaises(queue.QueueError):
                work_run(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R", "a2", "acquire", dict(token="t2", leaseSeconds=60), now)
            self.assertEqual(queue.progress(conn, "R")["items"], {"stale": 2})
            model.snapshot_id = original_snapshot
            with self.assertRaises(queue.QueueError):
                work_run(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R", "c1", "commit", payload, now)

    def test_durable_resume_and_changed_scope(self):
        model, entries, _, _ = fixture()
        model.config = {"projectId": "P"}
        with TemporaryDirectory() as temp:
            path = Path(temp) / "queue.sqlite"
            with closing(queue.open_queue(path)) as conn:
                with patch("combination_skeletons.queue.save_page", side_effect=RuntimeError("interrupted")):
                    with self.assertRaises(RuntimeError):
                        register_page(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R", 2)
                self.assertEqual(queue.progress(conn, "R")["enumerated"], "0")
                first = register_page(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R", 2)
                self.assertEqual(first["progress"]["items"], {"queued": 2})
                view = inspect_run(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R", "1", 2)
                self.assertEqual([r["ordinal"] for r in view["rows"]], ["1"])
                self.assertEqual(view["rows"][0]["state"], "queued")
                self.assertEqual(queue.progress(conn, "R")["enumerated"], "2")
                with self.assertRaises(ValueError):
                    inspect_run(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R", "3")
            with closing(queue.open_queue(path)) as conn:
                second = register_page(model, entries, "ordered_pair", ["OP-WR", "OP-RD"], conn, "R", 2)
                self.assertTrue(second["progress"]["exhausted"])
                self.assertEqual(second["progress"]["items"], {"queued": 4})
                with self.assertRaises(queue.QueueError):
                    register_page(model, entries, "simultaneous_pair", ["OP-RD", "OP-WR"], conn, "R")
                self.assertIsNone(register_page(model, entries, "ordered_pair",
                    ["OP-RD", "OP-WR"], conn, "R")["page"])
                model.snapshot_id = "changed"
                with self.assertRaises(queue.QueueError):
                    register_page(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], conn, "R")
                self.assertEqual(queue.progress(conn, "R")["items"], {"stale": 4})

    def test_cli_with_real_project_snapshot(self):
        with TemporaryDirectory() as temp:
            project = Path(temp) / "fifo"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            model = model_loader.load(project)
            _, entries, _, _ = fixture()
            anchors = [r["id"] for r in model.by_kind["Anchor"] if r["id"] in model.resolved]
            replacements = {"snap-fixture": model.snapshot_id, "COMP-FIFO": "CMP-FIFO",
                            "ANC-REQ-007": anchors[0], "ANC-REQ-004": anchors[1]}

            def replace(value):
                if isinstance(value, str):
                    return replacements.get(value, value)
                if isinstance(value, list):
                    return [replace(v) for v in value]
                if isinstance(value, dict):
                    return {k: replace(v) for k, v in value.items()}
                return value

            path = project / "analysis/catalog-test.json"
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(dict(catalog=replace(entries), cases=[])), encoding="utf8")
            command = [sys.executable, "-B", str(ROOT / "sael.py"), "--project", str(project),
                       "--format", "json", "combination-explore", "--input", "analysis/catalog-test.json",
                       "--kind", "ordered_pair", "--all-operations", "--size", "2"]

            def call(extra):
                return json.loads(subprocess.check_output(command + extra, text=True, encoding="utf8"))["data"]

            first = call([])
            second = call(["--cursor", json.dumps(first["cursor"])])
            self.assertEqual(first["total"], "4")
            self.assertEqual(second["cursor"]["nextOrdinal"], "4")
            self.assertTrue(second["cursor"]["exhausted"])
            saved = call(["--run-id", "real-run"])
            resumed = call(["--run-id", "real-run"])
            self.assertEqual(saved["progress"]["enumerated"], "2")
            self.assertEqual(resumed["progress"]["enumerated"], "4")
            inspected = call(["--run-id", "real-run", "--inspect", "--start", "2"])
            self.assertEqual([row["ordinal"] for row in inspected["rows"]], ["2", "3"])
            self.assertEqual(inspected["progress"]["enumerated"], "4")
            high_command = [sys.executable, "-B", str(ROOT / "sael.py"), "--project", str(project), "--format", "json",
                            "high-order-plan", "--input", "analysis/catalog-test.json", "--kind", "ordered_k",
                            "--operation", "OP-RD", "--operation", "OP-WR", "--arity", "4", "--max-arity", "6",
                            *[arg for _ in range(4) for arg in ("--domain", "CLK-FIFO")],
                            "--resources", '{"o1":[0,1]}']
            high = json.loads(subprocess.check_output(high_command, text=True, encoding="utf8"))["data"]
            self.assertEqual((high["stage"], high["skeletonTotal"], high["resourceAssignments"]), ("M3", "16", "2"))
            self.assertFalse(high["evaluated"] or high["approved"])
            registered = json.loads(subprocess.check_output(high_command + ["--register", "--budget", "2"],
                                                            text=True, encoding="utf8"))["registration"]
            self.assertEqual(registered["next"], "2")
            page = json.loads(subprocess.check_output(high_command + ["--registered-start", "0"],
                                                      text=True, encoding="utf8"))["registration"]
            self.assertEqual([row["ordinal"] for row in page["rows"]], ["0", "1"])
            triple_command = high_command.copy()
            triple_command[triple_command.index("--arity") + 1] = "3"
            triple_command.remove("--domain")
            triple_command.remove("CLK-FIFO")
            triple = json.loads(subprocess.check_output(triple_command, text=True, encoding="utf8"))["data"]
            self.assertEqual((triple["stage"], triple["skeletonTotal"]), ("M3", "8"))

    def test_catalog_paging_and_scope_binding(self):
        model, entries, _, _ = fixture()
        first = explore(model, entries, "ordered_pair", ["OP-WR", "OP-RD"], size=2)
        self.assertEqual(first["total"], "4")
        self.assertEqual(first["rows"][0]["value"], ("OP-RD", "OP-RD"))
        self.assertFalse(first['rows'][0]['symmetric'])
        self.assertEqual(first['rows'][0]['repeatedOperationIds'], ['OP-RD'])
        self.assertIn('transaction', first['rows'][0]['unexpandedDimensions'])
        simultaneous = explore(model, entries, 'simultaneous_pair', ['OP-WR', 'OP-RD'], size=3)
        self.assertTrue(all(row['symmetric'] for row in simultaneous['rows']))
        self.assertTrue(all(row['expansionState'] == 'not_expanded' for row in simultaneous['rows']))
        self.assertFalse(first["evaluated"])
        second = explore(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], first["cursor"], 2)
        self.assertTrue(second["cursor"]["exhausted"])
        self.assertEqual(second["rows"][-1]["value"], ("OP-WR", "OP-WR"))
        for kind, operations in (("simultaneous_pair", ["OP-RD", "OP-WR"]),
                                 ("ordered_pair", ["OP-RD"])):
            with self.assertRaises(ValueError):
                explore(model, entries, kind, operations, first["cursor"])
        model.snapshot_id = "changed"
        with self.assertRaises(ValueError):
            explore(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], first["cursor"])

    def test_invalid_catalog_and_selection_are_rejected(self):
        model, entries, _, _ = fixture()
        for operations in ([], ["OP-RD", "OP-RD"], ["UNKNOWN"]):
            with self.assertRaises(ValueError):
                explore(model, entries, "simultaneous_pair", operations)
        with self.assertRaises(ValueError):
            explore(model, entries + [entries[0]], "simultaneous_pair", ["OP-RD"])
        with self.assertRaises(ValueError):
            explore(model, entries, "simultaneous_pair", ["OP-RD"], [])

    def test_ai_count_and_self_evaluation_never_end_a_partly_enumerated_run(self):
        model, entries, _, _ = fixture()
        model.config = {"projectId": "P"}
        ops = ["OP-RD", "OP-WR"]
        t0, t1, t2 = ("2026-12-22T00:00:0%dZ" % n for n in (0, 1, 2))
        later = "2026-12-22T01:00:00Z"
        claim = json.dumps(dict(selfEvaluation="complete", generatedCount=999, allCovered=True))

        tokens = iter(range(100))

        def finish_two(conn):
            for _ in range(2):
                token = "w%d" % next(tokens)
                lease = queue.acquire(conn, "R", token, t0, later)
                queue.commit_item(conn, "R", lease["targetKey"], token, "proposed", t1, claim)

        with closing(queue.open_queue(":memory:")) as conn:
            first = register_page(model, entries, "ordered_pair", ops, conn, "R", 2)
            self.assertEqual(first["progress"]["remaining"], "2")
            finish_two(conn)
            self.assertEqual(queue.finalize(conn, "R", t2), "partial")
            view = inspect_run(model, entries, "ordered_pair", ops, conn, "R")
            self.assertEqual(view["progress"]["remaining"], "2")
            self.assertFalse(view["progress"]["exhausted"])
            register_page(model, entries, "ordered_pair", ops, conn, "R", 2)
            self.assertEqual(queue.finalize(conn, "R", t2), "partial")
            finish_two(conn)
            self.assertEqual(queue.finalize(conn, "R", t2), "completed")

    def test_product_path_reports_three_separate_completion_stages(self):
        model, entries, _, _ = fixture()
        model.config = {"projectId": "P"}
        ops = ["OP-RD", "OP-WR"]
        t0, t1, later = "2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z", "2026-01-01T01:00:00Z"
        with closing(queue.open_queue(":memory:")) as conn:
            partial = register_page(model, entries, "ordered_pair", ops, conn, "R", 2)["progress"]["completion"]
            self.assertEqual((partial["state"], partial["remaining"], partial["enumerationComplete"]),
                             ("partial", 2, False))
            register_page(model, entries, "ordered_pair", ops, conn, "R", 2)
            for index, status in enumerate(["blocked", "proposed", "proposed", "proposed"]):
                token = "w%d" % index
                lease = queue.acquire(conn, "R", token, t0, later)
                queue.commit_item(conn, "R", lease["targetKey"], token, status, t1, "{}")
            blocked = inspect_run(model, entries, "ordered_pair", ops, conn, "R")["progress"]["completion"]
            self.assertEqual((blocked["state"], blocked["enumerationComplete"], blocked["evaluationComplete"]),
                             ("enumerated", True, False))
            self.assertEqual((blocked["blocked"], blocked["evaluated"], blocked["total"]), (1, 3, 4))
            register_page(model, entries, "ordered_pair", ops, conn, "S", 4)
            for index in range(4):
                token = "s%d" % index
                lease = queue.acquire(conn, "S", token, t0, later)
                queue.commit_item(conn, "S", lease["targetKey"], token, "proposed", t1, "{}")
            done = inspect_run(model, entries, "ordered_pair", ops, conn, "S")["progress"]["completion"]
            self.assertEqual((done["state"], done["evaluationComplete"], done["reviewComplete"]),
                             ("evaluated", True, False))
            self.assertEqual((done["cursor"], done["total"], done["evaluated"]), ("4", 4, 4))

    def test_scope_with_unselected_and_not_enumerated_is_kept_across_exhaustion_and_inspect(self):
        model, entries, _, _ = fixture()
        model.config = {"projectId": "P"}
        ops = ["OP-RD", "OP-WR"]
        expected = explore(model, entries, "ordered_pair", ops)
        with closing(queue.open_queue(":memory:")) as conn:
            first = register_page(model, entries, "ordered_pair", ops, conn, "R", 2)
            self.assertEqual(first["scope"]["unselectedOperations"], expected["unselectedOperations"])
            self.assertEqual(first["scope"]["notEnumerated"], expected["scope"]["notEnumerated"])
            register_page(model, entries, "ordered_pair", ops, conn, "R", 2)
            exhausted = register_page(model, entries, "ordered_pair", ops, conn, "R", 2)
            self.assertIsNone(exhausted["page"])
            self.assertEqual(exhausted["scope"], first["scope"])
            view = inspect_run(model, entries, "ordered_pair", ops, conn, "R", "3", 1)
            self.assertEqual(view["scope"]["notEnumerated"], expected["scope"]["notEnumerated"])
            self.assertEqual(view["scope"]["unselectedOperations"], expected["unselectedOperations"])

    def test_catalog_change_stales_registered_targets_and_refuses_the_page(self):
        model, entries, _, _ = fixture()
        model.config = {"projectId": "P"}
        ops = ["OP-RD", "OP-WR"]
        changed = deepcopy(entries)
        changed[-1]["valueType"]["maximum"] = "9"
        with closing(queue.open_queue(":memory:")) as conn:
            register_page(model, entries, "ordered_pair", ops, conn, "R", 2)
            with self.assertRaises(queue.QueueError):
                register_page(model, changed, "ordered_pair", ops, conn, "R", 2)
            state = queue.progress(conn, "R")
            self.assertEqual((state["items"], state["enumerated"]), ({"stale": 2}, "2"))
            self.assertEqual(conn.execute("SELECT state FROM exploration_run WHERE run_id='R'").fetchone()[0], "stale")

    def test_removed_operation_stales_run_before_selection_validation(self):
        model, entries, _, _ = fixture()
        model.config = {'projectId': 'P'}
        with closing(queue.open_queue(':memory:')) as conn:
            register_page(model, entries, 'ordered_pair', ['OP-RD', 'OP-WR'], conn, 'R', 2)
            removed = [entry for entry in entries if entry['id'] != 'OP-WR']
            with self.assertRaises(queue.QueueError):
                register_page(model, removed, 'ordered_pair', ['OP-RD', 'OP-WR'], conn, 'R', 2)
            state = queue.progress(conn, 'R')
            self.assertEqual((state['enumerated'], state['items']), ('2', {'stale': 2}))

    def test_plan_fields_and_budget_are_frozen_with_the_run(self):
        model, entries, _, _ = fixture()
        model.config = {'projectId': 'P'}
        ops = ['OP-RD', 'OP-WR']
        with closing(queue.open_queue(':memory:')) as conn:
            plan = register_page(model, entries, 'ordered_pair', ops, conn, 'R', 2, budget='5')['scope']['plan']
        self.assertEqual((plan['revision'], plan['snapshotId'], plan['profileId'], plan['orderedAxes'],
                          plan['relationKinds'], plan['maxArity'], plan['maxCases'], plan['inputDigest']),
                         (1, model.snapshot_id, model.profile, ops, ['ordered_pair'], 3, '5', plan['id']))

    def test_empty_catalog_has_zero_total_and_no_rate(self):
        model, _, _, _ = fixture()
        model.config = {'projectId': 'P'}
        with closing(queue.open_queue(':memory:')) as conn:
            result = register_page(model, [], 'ordered_pair', [], conn, 'E', 2)
        self.assertEqual((result['progress']['total'], result['progress']['exhausted'], result['progress']['rate']),
                         ('0', True, None))

    def test_evaluation_counts_only_valid_results(self):
        model, entries, _, _ = fixture()
        model.config = {'projectId': 'P'}
        ops = ['OP-RD', 'OP-WR']
        t0, t1, later = '2026-01-01T00:00:00Z', '2026-01-01T00:00:01Z', '2026-01-01T01:00:00Z'
        with closing(queue.open_queue(':memory:')) as conn:
            register_page(model, entries, 'ordered_pair', ops, conn, 'R', 4)
            lease = queue.acquire(conn, 'R', 'w1', t0, later)
            queue.commit_item(conn, 'R', lease['targetKey'], 'w1', 'proposed', t1, '{}')
            self.assertEqual(inspect_run(model, entries, 'ordered_pair', ops, conn, 'R')['progress']['completion']['evaluated'], 1)
            conn.execute("UPDATE exploration_item SET evaluation_status='not_evaluated' WHERE run_id='R' AND target_key=?",
                         (lease['targetKey'],))
            forged = inspect_run(model, entries, 'ordered_pair', ops, conn, 'R')['progress']['completion']
            self.assertEqual((forged['evaluated'], forged['unknown']), (0, 1))

    def test_approve_and_cancel_follow_the_work_states(self):
        model, entries, _, _ = fixture()
        model.config = {'projectId': 'P'}
        ops = ['OP-RD', 'OP-WR']
        t0, t1, later = '2026-01-01T00:00:00Z', '2026-01-01T00:00:01Z', '2026-01-01T01:00:00Z'

        def status(conn, key):
            return conn.execute("SELECT status FROM exploration_item WHERE run_id='R' AND target_key=?", (key,)).fetchone()[0]

        def work(conn, request, action, key):
            return work_run(model, entries, 'ordered_pair', ops, conn, 'R', request, action, dict(targetKey=key), t1)

        with closing(queue.open_queue(':memory:')) as conn:
            register_page(model, entries, 'ordered_pair', ops, conn, 'R', 4)
            queued = conn.execute("SELECT target_key FROM exploration_item WHERE run_id='R' AND ordinal='1'").fetchone()[0]
            with self.assertRaises(queue.QueueError):
                work(conn, 'x0', 'cancel', queued)
            lease = queue.acquire(conn, 'R', 'w1', t0, later)
            work(conn, 'x1', 'cancel', lease['targetKey'])
            self.assertEqual(status(conn, lease['targetKey']), 'canceled')
            work(conn, 'x2', 'retry', lease['targetKey'])
            self.assertEqual(status(conn, lease['targetKey']), 'queued')
            acquired = queue.acquire(conn, 'R', 'w2', t0, later)
            queue.commit_item(conn, 'R', acquired['targetKey'], 'w2', 'proposed', t1, '{}')
            work(conn, 'x3', 'approve', acquired['targetKey'])
            self.assertEqual(status(conn, acquired['targetKey']), 'reviewed')
            with self.assertRaises(queue.QueueError):
                work(conn, 'x4', 'approve', queued)
            self.assertEqual(queue.progress(conn, 'R')['items'], {'reviewed': 1, 'queued': 3})
