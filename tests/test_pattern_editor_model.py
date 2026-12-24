from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import pattern_editor_model as pe


def base():
    return model_loader.load(ROOT / "examples/async_fifo").records["VP-AF-04"]


def trace(tid, relation, fid, to="EV-1"):
    return dict(kind="Trace", id=tid, relation=relation,
                **{"from": dict(id="VP-AF-04", fieldId=fid), "to": dict(id=to)})


class PatternEditorModelTest(unittest.TestCase):
    def setUp(self):
        self.d = pe.new_draft(base())

    def test_base_revision_and_diff(self):
        self.assertEqual(self.d["expectedRevision"], 1)
        self.assertEqual(pe.diff(self.d), [])
        pe.add_step(self.d, "e", "a")
        self.assertEqual([c["kind"] for c in pe.diff(self.d)], ["add"])

    def test_ids_issued_not_reused_and_independent_of_order(self):
        a = pe.add_step(self.d, "e", "a", after="ST-01")
        b = pe.add_step(self.d, "e", "b")
        self.assertEqual((a, b), ("ST-02", "ST-03"))
        pe.move(self.d, "stimulus", "ST-03", -2)
        pe.delete(self.d, "stimulus", "ST-03")
        self.assertEqual(pe.add_step(self.d, "e", "c"), "ST-04")

    def test_duplicate_new_id_move_keeps_ids(self):
        new = pe.duplicate(self.d, "expected", "CP-01")
        self.assertEqual(new, "CP-02")
        pe.move(self.d, "expected", "CP-02", -1)
        self.assertEqual([c["id"] for c in self.d["working"]["expected"]], ["CP-02", "CP-01"])
        with self.assertRaises(pe.DraftError):
            pe.move(self.d, "expected", "CP-02", -1)

    def test_stimulus_ref_must_exist(self):
        with self.assertRaises(pe.DraftError):
            pe.add_checkpoint(self.d, "ST-99", "t", "x", ["full"], ["OB-1"])
        with self.assertRaises(pe.DraftError):
            pe.set_stimulus_ref(self.d, "CP-01", "ST-99")

    def test_delete_step_refused_then_explicit_reassign(self):
        with self.assertRaises(pe.DraftError):
            pe.delete(self.d, "stimulus", "ST-01")
        new = pe.add_step(self.d, "e", "a")
        refs = pe.delete(self.d, "stimulus", "ST-01", reassign_to=new)
        self.assertEqual(refs["checkpoints"], ["CP-01"])
        self.assertEqual(self.d["working"]["expected"][0]["stimulusRef"], new)
        self.assertEqual(self.d["reassignments"][0]["fromId"], "ST-01")

    def test_delete_checkpoint_with_trace_and_evidence(self):
        traces = [trace("TR-1", "observed_by", "CP-01", "CHK"), trace("TR-2", "evidenced_by", "CP-01")]
        refs = pe.references(self.d, "expected", "CP-01", traces)
        self.assertEqual((refs["traces"], refs["evidence"]), (["TR-1", "TR-2"], ["EV-1"]))
        with self.assertRaises(pe.DraftError):
            pe.delete(self.d, "expected", "CP-01", traces)
        other = pe.duplicate(self.d, "expected", "CP-01")
        pe.delete(self.d, "expected", "CP-01", traces, reassign_to=other)
        self.assertFalse(self.d["reassignments"][0]["evidenceApplied"])
        self.assertEqual(traces[1]["from"]["fieldId"], "CP-01")

    def test_unreferenced_delete_and_unknown_id(self):
        pe.delete(self.d, "expected", "CP-01")
        with self.assertRaises(pe.DraftError):
            pe.delete(self.d, "expected", "CP-01")

    def test_tbd_fails_check(self):
        self.assertEqual(pe.check(self.d), [])
        pe.set_expected(self.d, "CP-01", None)
        self.assertNotIn("expected", self.d["working"]["expected"][0])
        self.assertEqual(pe.check(self.d)[0]["code"], "expected-tbd")
        pe.set_expected(self.d, "CP-01", "TBD")
        self.assertEqual(pe.check(self.d)[0]["code"], "expected-tbd")
        pe.set_expected(self.d, "CP-01", "full保持")
        self.assertEqual(pe.check(self.d), [])
        cid = pe.add_checkpoint(self.d, "ST-01", "t", None, ["full"], ["OB-AF-04"])
        self.assertEqual(pe.check(self.d), [dict(id=cid, code="expected-tbd")])

    def test_typed_vs_free_fields(self):
        pe.set_typed_field(self.d, "reset", free_text="async low")
        pe.set_typed_field(self.d, "domain", typed={"clock": "wclk"})
        self.assertEqual(self.d["typedFields"]["reset"]["mode"], "free")
        self.assertEqual(self.d["typedFields"]["domain"]["mode"], "typed")
        with self.assertRaises(pe.DraftError):
            pe.set_typed_field(self.d, "sample", free_text="x", typed={})
        with self.assertRaises(pe.DraftError):
            pe.set_typed_field(self.d, "unknown", free_text="x")

    def test_observation_and_checker_link_separate(self):
        ob = lambda **k: pe.observation_status(self.d, "CP-01", **k)
        self.assertEqual(ob(), dict(observablePresent="unknown", checkerLink="unknown"))
        links = [trace("TR-1", "observed_by", "CP-01", "CHK")]
        self.assertEqual(ob(existing_observables=["full", "empty"], approved_trace_ids=set(), traces=links),
                         dict(observablePresent=True, checkerLink="unapproved"))
        self.assertEqual(ob(existing_observables=["full"], approved_trace_ids={"TR-1"}, traces=links),
                         dict(observablePresent=False, checkerLink="approved"))
        self.assertEqual(ob(existing_observables=[], approved_trace_ids=set())["checkerLink"], "none")

    def test_profile_is_kept_from_base_and_not_inferred(self):
        profiles = self.d["base"]["profiles"]
        other = dict(base(), profiles=["__other_profile__"])
        d2 = pe.new_draft(other)
        self.assertEqual(d2["working"]["profiles"], ["__other_profile__"])
        self.assertEqual(self.d["working"]["profiles"], profiles)
        self.assertNotEqual(profiles, d2["working"]["profiles"])
        for draft in (self.d, d2):
            self.assertEqual(pe.diff(draft), [])
            self.assertEqual(pe.check(draft), [])
            self.assertEqual(pe.observation_status(draft, "CP-01"),
                             dict(observablePresent="unknown", checkerLink="unknown"))

    def test_typed_field_content_is_not_validated_without_spec(self):
        pe.set_typed_field(self.d, "post", typed={})
        self.assertEqual(self.d["typedFields"]["post"], dict(mode="typed", value={}))
        with self.assertRaises(pe.DraftError):
            pe.set_typed_field(self.d, "post", typed=["x"])
        with self.assertRaises(pe.DraftError):
            pe.set_typed_field(self.d, "post", free_text=1)
        pe.set_typed_field(self.d, "post")
        self.assertNotIn("post", self.d["typedFields"])

    def test_new_draft_boundaries(self):
        with self.assertRaises(pe.DraftError):
            pe.new_draft(dict(base(), revision=None))
        with self.assertRaises(pe.DraftError):
            pe.new_draft(None)

    def test_save_revision_conflict(self):
        self.assertEqual(pe.check_save(self.d, 1), [])
        with self.assertRaises(pe.DraftError):
            pe.check_save(self.d, 2)

    def test_base_untouched_and_invalid_base(self):
        pe.set_expected(self.d, "CP-01", "changed")
        self.assertEqual(self.d["base"]["expected"][0]["expected"], "full保持、安全側回復")
        with self.assertRaises(pe.DraftError):
            pe.new_draft({"kind": "Requirement"})


if __name__ == "__main__":
    unittest.main()
