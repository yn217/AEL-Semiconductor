"""#62 / PRD-011 (AT-009/024/027): the spec, the RTL and the verification code are each revised on their own in a real project that
holds an approved link review. For every revision the impacted IDs, the review-needed state of the old approval and the approval
history have to agree: only the changed file is reported as changed, the links that depend on it are listed for review, an approval
whose evidence moved is no longer current (and cannot be re-approved on the spot), an unrelated approval is left alone, and the
old approval record itself is never rewritten."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import change_impact
import model_loader
import reviews

TARGET = "TR-RTL-003-B"          # REQ-FIFO-003-B implemented_by ART-RTL, anchored in the spec and the RTL


# RTL ranges can relocate when their text is unique. Change the actual
# pointer update to exercise invalidated evidence, rather than a line shift.
def edit_spec(text):
    return text.replace("Full", "Fully", 1)


def edit_source(text):
    return "// revised\n" + text

def edit_rtl(text):
    old = "wr_ptr <= next_ptr(wr_ptr);"
    if text.count(old) != 1:
        raise AssertionError("Expected one write pointer update")
    return text.replace(old, "wr_ptr <= '0;", 1)


CASES = (
    ("spec", "ART-SPEC", "specs/fifo.md", edit_spec, "stale"),
    ("rtl", "ART-RTL", "rtl/sync_fifo.sv", edit_rtl, "stale"),
    ("verification", "ART-SVA", "verif/fifo_sva.sv", edit_source, "approved"),   # TR-RTL-003-B does not rest on the SVA
)


class ThreeKindChangeImpact(unittest.TestCase):
    def test_review_scope_binds_changed_source_even_when_target_is_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            project, baseline, _ = self.approved_project(directory)
            path = project / 'rtl/sync_fifo.sv'
            original = path.read_text(encoding='utf-8')
            scopes = []
            for replacement in ("wr_ptr <= '0;", "wr_ptr <= wr_ptr;"):
                path.write_text(original.replace('wr_ptr <= next_ptr(wr_ptr);', replacement, 1), encoding='utf-8')
                current = model_loader.load(project, previous=baseline)
                rows = {row['id']: row for row in change_impact.compare(baseline, current)}
                scopes.append(rows[TARGET]['scopeDigest'])
            self.assertNotEqual(*scopes)

    def approved_project(self, directory):
        project = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(directory) / "p", ignore=shutil.ignore_patterns(".sael-cache"))
        base = model_loader.load(project)
        state = reviews.describe(base, base.records[TARGET])
        review_id = reviews.write(project, base, "/api/v1/reviews", dict(
            profileId=base.profile, expectedSnapshotId=base.snapshot_id, targetId=TARGET, targetDigest=state["targetDigest"],
            decision="approved", reason="Check both guard and pointer update"))
        base = model_loader.load(project)
        self.assertEqual(reviews.describe(base, base.records[TARGET])["reviewState"], "approved")
        return project, base, review_id

    def test_each_revision_reports_its_own_impact_and_keeps_the_approval_history_consistent(self):
        for label, artifact, relative, edit, expected_state in CASES:
            with self.subTest(change=label), tempfile.TemporaryDirectory() as directory:
                project, base, review_id = self.approved_project(directory)
                review_file = next((project / ".sael" / "reviews").glob("*.json"))
                review_bytes = review_file.read_bytes()
                path = project / relative
                path.write_text(edit(path.read_text(encoding="utf-8")), encoding="utf-8")
                current = model_loader.load(project, previous=base)
                rows = change_impact.compare(base, current)
                by_id = {row["id"]: row for row in rows}
                changed = sorted(row["id"] for row in rows if row["change"] == "source_changed")
                self.assertEqual(changed, [artifact])                                         # only the edited file changed
                self.assertTrue(any(row["kind"] == "Trace" for row in rows))
                sva_links = [key for key, record in base.records.items() if record["kind"] == "Trace" and record["to"]["id"] == "ART-SVA"]
                if label == "verification":
                    self.assertTrue(sva_links)
                    self.assertTrue(set(sva_links) <= set(by_id), "links to the revised verification file are not listed for review")
                    self.assertTrue(any(row["kind"] == "VerificationPattern" for row in rows))
                if label in ("spec", "rtl"):
                    self.assertIn(TARGET, by_id)                                              # the approved link itself is listed
                    self.assertEqual(by_id[TARGET]["change"], "review_candidate")
                state = reviews.describe(current, current.records[TARGET])
                self.assertEqual(state["reviewState"], expected_state)
                self.assertEqual(state["canApprove"], expected_state != "stale")              # stale evidence cannot simply be re-approved
                self.assertEqual(review_file.read_bytes(), review_bytes)                      # the old approval is history, never rewritten
                self.assertEqual([r["id"] for r in current.by_kind["Review"]], [r["id"] for r in base.by_kind["Review"]])
                self.assertEqual(current.records[review_id]["decision"], "approved")
                self.assertEqual(hashlib.sha256(review_file.read_bytes()).hexdigest(), hashlib.sha256(review_bytes).hexdigest())

    def test_the_three_revisions_do_not_leak_into_each_other(self):
        impacted = {}
        for label, artifact, relative, edit, _state in CASES:
            with tempfile.TemporaryDirectory() as directory:
                project, base, _ = self.approved_project(directory)
                path = project / relative
                path.write_text(edit(path.read_text(encoding="utf-8")), encoding="utf-8")
                impacted[label] = {row["id"] for row in change_impact.compare(base, model_loader.load(project, previous=base))}
        self.assertNotEqual(impacted["spec"], impacted["rtl"])
        self.assertNotEqual(impacted["rtl"], impacted["verification"])
        self.assertNotEqual(impacted["spec"], impacted["verification"])
        for label, artifact, *_ in CASES:
            self.assertIn(artifact, impacted[label])

    def test_three_consecutive_revisions_keep_each_step_impact_and_the_approval_history(self):
        with tempfile.TemporaryDirectory() as directory:
            project, first, review_id = self.approved_project(directory)
            review_file = next((project / ".sael" / "reviews").glob("*.json"))
            review_bytes = review_file.read_bytes()
            previous, states = first, []
            for label, artifact, relative, edit, _state in CASES:
                path = project / relative
                path.write_text(edit(path.read_text(encoding="utf-8")), encoding="utf-8")
                current = model_loader.load(project, previous=previous)
                rows = change_impact.compare(previous, current)
                changed = sorted(r["id"] for r in rows if r["change"] == "source_changed")
                self.assertEqual(changed, [artifact], label)                                  # each step reports only its own file
                self.assertNotEqual(current.snapshot_id, previous.snapshot_id)
                states.append(reviews.describe(current, current.records[TARGET]))
                self.assertEqual(review_file.read_bytes(), review_bytes, label)               # history is untouched at every step
                self.assertEqual(current.records[review_id]["decision"], "approved")
                previous = current
            self.assertEqual(states[0]["reviewState"], "stale")
            self.assertEqual(states[1]["reviewState"], "stale")
            self.assertEqual(states[2]["reviewState"], "stale")                               # a later unrelated revision does not revive it
            self.assertFalse(states[2]["canApprove"])
            total = change_impact.compare(first, previous)
            self.assertEqual(sorted(r["id"] for r in total if r["change"] == "source_changed"),
                             sorted(c[1] for c in CASES))

    def test_http_reports_all_three_revision_kinds_with_fixed_snapshots(self):
        import serve
        for label, artifact, relative, edit, _state in CASES:
            with self.subTest(change=label), tempfile.TemporaryDirectory() as directory:
                project, base, _ = self.approved_project(directory)
                state = serve.State(type("Project", (), dict(project=project, profile=None))())
                state.publish(base)
                path = project / relative
                path.write_text(edit(path.read_text(encoding="utf8")), encoding="utf8")
                current = state.publish(model_loader.load(project, previous=base))
                with ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
                    server.state, server.project = state, project
                    thread = Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        url = (f"http://127.0.0.1:{server.server_port}/api/v1/change-impact"
                               f"?snapshot={current.snapshot_id}&baseline={base.snapshot_id}")
                        def page(start):
                            with urlopen(Request(url + f"&start={start}", headers={"X-SAEL-Session": state.token})) as response:
                                return json.load(response)
                        result = page(0)
                        rows = list(result["items"])
                        while result["next"] is not None:
                            result = page(result["next"])
                            self.assertEqual(result["baselineSnapshotId"], base.snapshot_id)
                            rows.extend(result["items"])
                        self.assertEqual(len(rows), result["total"])
                        self.assertEqual([r["id"] for r in rows if r["change"] == "source_changed"], [artifact])
                        self.assertTrue(any(r["kind"] == "Trace" for r in rows))
                        with self.assertRaises(HTTPError) as missing:
                            urlopen(Request(url.replace(base.snapshot_id, '0' * 64), headers={"X-SAEL-Session": state.token}))
                        self.assertEqual(missing.exception.code, 409)
                    finally:
                        server.shutdown()
                        thread.join(2)


if __name__ == "__main__":
    unittest.main()
