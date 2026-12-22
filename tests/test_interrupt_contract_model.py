"""#340 / docs/45 §9.1: InterruptSource / Route / ExceptionRule candidate types. Candidate contract, not an adopted schema."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import interrupt_model as im

U = {"state": "unknown"}


def common(rid, kind, **kw):
    return dict(schemaVersion=1, id=rid, kind=kind, snapshotId="S1", profileId="P1", instancePath=["top"],
                sourceAnchorRefs=["ANC-1"], lifecycle="draft", **kw)


def source(**kw):
    base = dict(triggerKind="level", polarity="active_high", domainRef=U, pendingRule="set_on_event",
                maskStage="before_pending", clearRule="w1c", priorityRef=U, routeRefs=["RT-1"])
    return common("INT-1", "InterruptSource", **dict(base, **kw))


def route(**kw):
    base = dict(sourceRef="INT-1", destinationRef=U, aggregationRule="or", domainCrossingRef={"state": "notApplicable"})
    return common("RT-1", "Route", **dict(base, **kw))


def exc(**kw):
    base = dict(cause="bus_error", reportingEvent="status.err", recoveryAction=U, sideEffects=[], priority=U)
    return common("EX-1", "ExceptionRule", **dict(base, **kw))


def codes(findings):
    return sorted(f["code"] for f in findings)


class Types(unittest.TestCase):
    def test_well_formed_records(self):
        for record in (source(), route(), exc(), exc(sideEffects={"state": "undefined"})):
            self.assertEqual(im.check_record(record), [])

    def test_missing_field_is_not_defaulted(self):
        for record, field in ((source(), "maskStage"), (route(), "aggregationRule"), (exc(), "priority")):
            del record[field]
            found = im.check_record(record)
            self.assertEqual([(f["code"], f["field"]) for f in found], [("MISSING_FIELD", field)])

    def test_bad_values(self):
        self.assertEqual(codes(im.check_record(source(triggerKind="pulse"))), ["BAD_FIELD"])
        self.assertEqual(codes(im.check_record(source(polarity=""))), ["BAD_FIELD"])
        self.assertEqual(codes(im.check_record(exc(priority=0))), ["BAD_FIELD"])        # 0 is not 'undefined'
        self.assertEqual(codes(im.check_record(route(destinationRef={"state": "none"}))), ["BAD_FIELD"])
        self.assertEqual(codes(im.check_record(source(extra=1))), ["BAD_FIELD"])
        self.assertEqual(im.check_record({"kind": "Pending"})[0]["code"], "UNKNOWN_KIND")
        self.assertEqual(im.check_record(None)[0]["code"], "UNKNOWN_KIND")

    def test_states_are_kept_apart(self):
        record = source(polarity={"state": "undefined"}, maskStage={"state": "notApplicable"}, clearRule=U)
        self.assertEqual(im.undetermined(record), {"unknown": ["domainRef", "clearRule", "priorityRef"],
                                                   "undefined": ["polarity"], "notApplicable": ["maskStage"]})


class Sets(unittest.TestCase):
    def check(self, records, snapshot="S1", profile="P1"):
        return im.check_set(records, snapshot_id=snapshot, profile_id=profile)

    def test_consistent_set(self):
        self.assertEqual(self.check([source(), route(), exc()]), [])

    def test_snapshot_and_profile_mismatch(self):
        self.assertEqual(codes(self.check([source(), route()], snapshot="S2")), ["SNAPSHOT_MISMATCH"] * 2)
        self.assertEqual(codes(self.check([source(), route()], profile="P2")), ["PROFILE_MISMATCH"] * 2)

    def test_dangling_and_inconsistent_refs(self):
        self.assertEqual(codes(self.check([source()])), ["ROUTE_REF_UNRESOLVED"])
        self.assertEqual(codes(self.check([route()])), ["SOURCE_REF_UNRESOLVED"])
        self.assertEqual(codes(self.check([source(routeRefs=[]), route()])), ["ROUTE_NOT_LISTED_BY_SOURCE"])
        other = dict(source(routeRefs=[]), id="INT-2")
        self.assertEqual(codes(self.check([source(), route(sourceRef="INT-2"), other])),
                         ["ROUTE_NOT_LISTED_BY_SOURCE", "ROUTE_SOURCE_MISMATCH"])
        self.assertEqual(codes(self.check([source(domainRef="CLK-A"), route()])), ["REF_UNRESOLVED"])

    def test_duplicate_id(self):
        self.assertIn("DUPLICATE_ID", codes(self.check([exc(), exc()])))


if __name__ == "__main__":
    unittest.main()
