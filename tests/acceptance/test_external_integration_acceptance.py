"""docs/95 §6 / §8.6 acceptance tests (EXT-D01..D07, SYS-95-01..04).

Expectations are derived from the spec text, not from product output.
The product module `external_integration` (issues #542-#544) does not exist yet;
until it does, every test fails with ImportError. Nothing is skipped or xfailed.

Interface the tests expect (proposed, needs contract review):
  resolve_selection(message, state, manifest, mapping, follow) -> dict(status, autoReveal, candidates, emitted)
  apply_overlay(diagram, resolved) -> new diagram dict (input untouched)
  diagram_digest(diagram) -> str
  open_viewer(project_root, tool_online) -> dict(browsable, toolStatus, diagram)
  record_acceptance(case_id, executed, passed) -> dict(result)
status in: resolved/ambiguous/missing/stale/unsupported/offline (docs/95 §8.2).
"""
import copy
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
CONTRACTS = ROOT / "tests/contracts"


def api():
    import external_integration
    return external_integration


STATE = dict(snapshotId="snap-1", profileId="default", artifactDigest="new", mappingApproved=True)
MANIFEST = dict(toolId="diagram-harness", toolVersion="1", contractVersion="1",
                readCapabilities=["read"], writeCapabilities=[], limitations=[],
                selectionKinds=["instance", "port", "net", "signal_slice", "time_range", "diagram_element"],
                coordinateKinds=["cycle", "absolute"])
MAPPING = {"u_fifo/u_mem": "INST-MEM-A", "u_other/u_mem": "INST-MEM-B"}


def message(**kw):
    base = dict(messageId="m1", correlationToken="tok-1", originClientId="ext", snapshotId="snap-1",
                profileId="default",
                artifactRef=dict(toolId="diagram-harness", artifactId="art", revisionDigest="new",
                                 profileId="default", kind="diagram"),
                selectionKind="instance",
                selectionPayload=dict(path=["u_fifo", "u_mem"]), cause="user")
    base.update(kw)
    return base


def resolve(msg, state=STATE, manifest=MANIFEST, mapping=MAPPING, follow=True):
    return api().resolve_selection(copy.deepcopy(msg), dict(state), copy.deepcopy(manifest),
                                   dict(mapping), follow)


def diagram():
    return dict(instances=[dict(id="INST-MEM-A", x=10, y=20), dict(id="INST-MEM-B", x=50, y=20)],
                wires=[dict(id="W1", from_="INST-MEM-A", to="INST-MEM-B")])


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


class ExtD(unittest.TestCase):
    def test_typed_range_rejects_undeclared_coordinate_and_keeps_endpoints(self):
        ref = dict(type="ExternalArtifactRef", toolId="wave", artifactId="a",
                   revisionDigest="sha256:" + "a" * 64, profileId="P", kind="waveform")
        manifest = dict(type="CapabilityManifest", toolId="wave", toolVersion="1", contractVersion="1",
                        readCapabilities=["read"], selectionKinds=["time_range"],
                        coordinateKinds=["absolute"], writeCapabilities=[], limitations=[])
        msg = dict(type="SelectionMessage", messageId="m", correlationToken="t", originClientId="c",
                   snapshotId="S", profileId="P", artifactRef=ref, selectionKind="time_range", cause="user",
                   selectionPayload=dict(elementId="q", coordinate=dict(kind="absolute", unit="ns", start=2, end=4)))
        state = dict(snapshotId="S", profileId="P", artifactDigest=ref["revisionDigest"], timeUnit="ps")
        result = api().resolve_selection(msg, state, manifest, {"q": "local-q"})
        self.assertEqual(result["candidates"], [dict(kind="absolute", unit="ps", start=2000, end=4000)])
        self.assertEqual(result["signalTarget"], "local-q")
        self.assertEqual(api().resolve_selection(msg, state, manifest, {})["status"], "missing")
        manifest["coordinateKinds"] = ["localEdge"]
        self.assertEqual(api().resolve_selection(msg, state, manifest, {"q": "local-q"})["status"], "unsupported")

    def test_d01_stale_digest_not_followed(self):
        ok = resolve(message())
        self.assertEqual(ok["status"], "resolved")
        self.assertTrue(ok["autoReveal"])
        old = message(artifactRef=dict(message()["artifactRef"], revisionDigest="old"))
        bad = resolve(old)
        self.assertEqual(bad["status"], "stale")
        self.assertFalse(bad["autoReveal"])

    def test_d01_follow_off_does_not_reveal(self):
        self.assertFalse(resolve(message(), follow=False)["autoReveal"])

    def test_d02_same_name_instances_distinguished(self):
        a = resolve(message(selectionPayload=dict(path=["u_fifo", "u_mem"])))
        b = resolve(message(selectionPayload=dict(path=["u_other", "u_mem"])))
        self.assertEqual((a["status"], b["status"]), ("resolved", "resolved"))
        self.assertEqual(a["candidates"], ["INST-MEM-A"])
        self.assertEqual(b["candidates"], ["INST-MEM-B"])

    def test_d02_name_only_is_ambiguous(self):
        r = resolve(message(selectionPayload=dict(path=["u_mem"], nameOnly=True)),
                    mapping={"u_mem": ["INST-MEM-A", "INST-MEM-B"]})
        self.assertEqual(r["status"], "ambiguous")
        self.assertFalse(r["autoReveal"])
        self.assertEqual(sorted(r["candidates"]), ["INST-MEM-A", "INST-MEM-B"])

    def test_d03_overlay_keeps_base_digest(self):
        d = diagram()
        before = digest(d)
        out = api().apply_overlay(d, resolve(message()))
        self.assertEqual(digest(d), before)
        base = {k: out[k] for k in ("instances", "wires")}
        self.assertEqual(digest(base), before)
        self.assertIn("INST-MEM-A", json.dumps(out.get("overlay")))

    def test_d03_fault_overlay_that_moves_element_is_detectable(self):
        d = diagram()
        moved = copy.deepcopy(d)
        moved["instances"][0]["x"] = 11
        self.assertNotEqual(digest(moved), digest(d))
        out = api().apply_overlay(d, resolve(message()))
        self.assertEqual(out["instances"][0]["x"], 10)

    def test_d04_correlation_token_stops_loop(self):
        first = resolve(message())
        self.assertTrue(first["emitted"])
        again = api().resolve_selection(message(), dict(STATE, seenTokens=["tok-1"]),
                                        copy.deepcopy(MANIFEST), dict(MAPPING), True)
        self.assertFalse(again["emitted"])
        fresh = api().resolve_selection(message(correlationToken="tok-2"),
                                        dict(STATE, seenTokens=["tok-1"]),
                                        copy.deepcopy(MANIFEST), dict(MAPPING), True)
        self.assertTrue(fresh["emitted"])

    def test_d04_programmatic_cause_not_reemitted(self):
        self.assertFalse(resolve(message(cause="programmatic"))["emitted"])

    def test_d05_cross_domain_cycle_not_synced(self):
        same = resolve(message(selectionKind="time_range",
                               selectionPayload=dict(domainRef="clkA", localEdge=5)),
                       state=dict(STATE, activeDomain="clkA"))
        self.assertEqual(same["status"], "resolved")
        cross = resolve(message(selectionKind="time_range",
                                selectionPayload=dict(domainRef="clkB", localEdge=5)),
                        state=dict(STATE, activeDomain="clkA"))
        self.assertNotEqual(cross["status"], "resolved")
        self.assertFalse(cross["autoReveal"])

    def test_d06_offline_tool_keeps_viewing(self):
        with TemporaryDirectory() as tmp:
            on = api().open_viewer(tmp, tool_online=True)
            off = api().open_viewer(tmp, tool_online=False)
        self.assertTrue(on["browsable"])
        self.assertTrue(off["browsable"])
        self.assertEqual(off["toolStatus"], "offline")
        self.assertEqual(off["diagram"], on["diagram"])

    def test_d07_unsupported_kind_generates_nothing(self):
        d = diagram()
        r = resolve(message(selectionKind="hologram"))
        self.assertEqual(r["status"], "unsupported")
        out = api().apply_overlay(d, r)
        self.assertEqual(out["instances"], d["instances"])
        self.assertEqual(out["wires"], d["wires"])

    def test_d07_supported_kind_missing_mapping_is_missing(self):
        r = resolve(message(selectionPayload=dict(path=["nowhere"])))
        self.assertEqual(r["status"], "missing")
        out = api().apply_overlay(diagram(), r)
        self.assertEqual(len(out["instances"]), 2)
        self.assertEqual(len(out["wires"]), 1)


class Sys95(unittest.TestCase):
    def test_01_no_false_sync(self):
        self.assertEqual(resolve(message(artifactRef=dict(message()["artifactRef"],
                                                          revisionDigest="old")))["status"], "stale")
        self.assertEqual(resolve(message(selectionKind="bogus"))["status"], "unsupported")
        self.assertEqual(api().resolve_selection(message(), dict(STATE, toolOnline=False),
                                                 MANIFEST, MAPPING, True)["status"], "offline")

    def test_01_time_unit_difference(self):
        ns = message(selectionKind="time_range", selectionPayload=dict(tick=2, unit="ns"))
        ps_ok = resolve(ns, state=dict(STATE, timeUnit="ps", expectedTick=2000))
        self.assertEqual(ps_ok["status"], "resolved")
        wrong = resolve(message(selectionKind="time_range", selectionPayload=dict(tick=2000, unit="ns")),
                        state=dict(STATE, timeUnit="ps", expectedTick=2000))
        self.assertNotEqual(wrong["status"], "resolved")
        self.assertFalse(wrong["autoReveal"])

    def test_02_mixed_snapshot_or_profile_rejected(self):
        self.assertEqual(resolve(message())["status"], "resolved")
        for kw in (dict(snapshotId="snap-2"), dict(profileId="other")):
            r = resolve(message(**kw))
            self.assertNotEqual(r["status"], "resolved", kw)
            self.assertFalse(r["autoReveal"], kw)

    def test_03_failures_explicit_and_canonical_protected(self):
        with TemporaryDirectory() as tmp:
            canon = Path(tmp) / "spec.json"
            canon.write_text('{"a":1}', "utf8")
            before = canon.read_bytes()
            for status in ("failed", "interrupted", "unsupported"):
                r = api().resolve_selection(message(), dict(STATE, injectedFailure=status),
                                            MANIFEST, MAPPING, True)
                self.assertEqual(r["status"], status)
                self.assertFalse(r.get("autoReveal"))
            self.assertEqual(canon.read_bytes(), before)

    def test_04_unexecuted_is_not_pass(self):
        self.assertNotEqual(api().record_acceptance("EXT-D01", executed=False, passed=True)["result"], "pass")
        self.assertEqual(api().record_acceptance("EXT-D01", executed=True, passed=True)["result"], "pass")
        self.assertEqual(api().record_acceptance("EXT-D01", executed=True, passed=False)["result"], "fail")

    def test_04_oracle_matches_resolution(self):
        oracle = {c["id"]: c for c in json.loads((CONTRACTS / "system-integration-oracles.json").read_text("utf8"))["cases"]}
        case = oracle["EXT-D01"]
        msg = message(artifactRef=dict(message()["artifactRef"], revisionDigest=case["input"]["artifactDigest"]))
        r = resolve(msg, state=dict(STATE, artifactDigest=case["input"]["currentDigest"]))
        self.assertEqual(r["status"], case["expected"]["status"])
        self.assertEqual(r["autoReveal"], case["expected"]["autoReveal"])

    def test_04_contract_cases_not_claimed_as_passed(self):
        data = json.loads((CONTRACTS / "system-integration-detail-cases.json").read_text("utf8"))
        ext = [c for c in data["cases"] if c["document"] == "95-external-integration.md"]
        self.assertEqual([c["id"] for c in ext], ["EXT-D%02d" % i for i in range(1, 8)])
        for c in ext:
            self.assertNotEqual(c["status"], "pass")


if __name__ == "__main__":
    unittest.main()
