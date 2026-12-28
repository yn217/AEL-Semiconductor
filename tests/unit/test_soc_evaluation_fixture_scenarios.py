"""docs/99 8.4 operation scenarios: fixture-backed evaluator input, read API route and OpenAPI entry."""
import json, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import soc_evaluation_fixture as fx

FIXTURE = ROOT / "examples" / "soc_eval"


class ScenarioInputs(unittest.TestCase):
    def test_every_kind_builds_from_recorded_files(self):
        for kind in fx.SCENARIO_KINDS:
            with self.subTest(kind=kind):
                data = fx.scenario_for(FIXTURE, kind)
                self.assertEqual(data["kind"], kind)
                self.assertEqual(data["fixtureId"], "sael_eval_soc")

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            fx.scenario_for(FIXTURE, "nope")

    def test_missing_fixture_returns_none_not_empty_pass(self):
        self.assertIsNone(fx.scenario_for(ROOT / "no_such_fixture", "multi-ip-impact"))

    def test_requirement_chain_has_no_pattern_or_waveform_records(self):
        stages = {r["stage"] for r in fx.scenario_for(FIXTURE, "requirement-chain")["records"]}
        self.assertEqual(stages, {"specification", "rtl", "oracle"})
        oracles = [r for r in fx.scenario_for(FIXTURE, "requirement-chain")["records"] if r["stage"] == "oracle"]
        self.assertTrue(all(r["executionStatus"] == "not_implemented" for r in oracles))
        self.assertFalse(any(r["id"].endswith("README.md") for r in fx.scenario_for(FIXTURE, "requirement-chain")["records"]))

    def test_multi_ip_uses_recorded_connections_not_just_inventory(self):
        records = fx.scenario_for(FIXTURE, "multi-ip-impact")["records"]
        instances = {r["instancePath"]: r["ip"] for r in records if r["stage"] == "rtl"}
        edges = [r for r in records if r["stage"] == "connection"]
        self.assertTrue(edges)
        self.assertTrue(all(e["from"] in instances and e["to"] in instances for e in edges))

    def test_same_name_instances_share_a_definition(self):
        recs = fx.scenario_for(FIXTURE, "same-name-instance")["records"]
        self.assertEqual(sorted(r["instancePath"] for r in recs), ["u_cdc_req", "u_cdc_resp"])
        self.assertEqual({r["ip"] for r in recs}, {"async_fifo"})

    def test_cells_and_diagram_have_no_recorded_data(self):
        self.assertEqual(fx.scenario_for(FIXTURE, "combination-gap")["records"], [])
        self.assertEqual(fx.scenario_for(FIXTURE, "diagram-overlay")["records"], [])

    def test_profile_and_version_are_passed_only_when_given(self):
        self.assertNotIn("profile", fx.scenario_for(FIXTURE, "profile-change"))
        self.assertEqual(fx.scenario_for(FIXTURE, "profile-change", target_profile="P2")["profile"], "P2")
        self.assertNotIn("currentVersion", fx.scenario_for(FIXTURE, "stale-evidence"))
        self.assertEqual(fx.scenario_for(FIXTURE, "stale-evidence", version="S2")["currentVersion"], "S2")

    def test_stale_evidence_is_synthetic_and_never_counts(self):
        recs = fx.scenario_for(FIXTURE, "stale-evidence")["records"]
        self.assertTrue(recs and all(r["executionStatus"] == "demo" for r in recs))


class ScaleSeparation(unittest.TestCase):
    def test_scale_is_recorded_under_its_own_fixture_id(self):
        data = fx.scenario_for(FIXTURE, "scale-measurement")
        self.assertNotEqual(data["fixtureId"], fx.FIXED_96_FIXTURE_ID)
        manifest = json.loads((FIXTURE / "manifest.json").read_text(encoding="utf-8"))
        contract = json.loads((FIXTURE / "mutations/baseline/contract.json").read_text(encoding="utf-8"))
        self.assertEqual(data["measurement"]["records"],
                         len(manifest["artifactDigests"]) + len(manifest["oracleRefs"])
                         + len(manifest["mutationRefs"]) + len(contract["ipBindings"]))
        self.assertGreater(data["measurement"]["records"], 0)

    def test_fixed_96_fixture_id_is_refused(self):
        with self.assertRaises(ValueError):
            fx.scale_record({"fixtureId": fx.FIXED_96_FIXTURE_ID}, {})
        with self.assertRaises(ValueError):
            fx.scale_record({}, {})

    def test_scale_does_not_change_manifest(self):
        before = (FIXTURE / "manifest.json").read_bytes()
        fx.scenario_for(FIXTURE, "scale-measurement")
        self.assertEqual((FIXTURE / "manifest.json").read_bytes(), before)


class ReadApi(unittest.TestCase):
    def test_openapi_documents_route_with_all_kinds(self):
        api = json.loads((ROOT / "contracts" / "api" / "openapi.json").read_text(encoding="utf-8"))
        op = api["paths"]["/api/v1/soc-evaluation"]["get"]
        params = {p["name"]: p for p in op["parameters"]}
        self.assertTrue(params["snapshot"]["required"] and params["profile"]["required"])
        self.assertEqual(tuple(params["kind"]["schema"]["enum"]), fx.SCENARIO_KINDS)

    def test_route_requires_pinned_snapshot_profile_and_known_kind(self):
        import api_read

        class M:  # minimal model: only what View.get touches before routing
            pass
        view = api_read.View.__new__(api_read.View)
        view.model = type("M", (), dict(profile="P1", diagnostics=[]))()
        view.snapshot = "S1"
        import hashlib, os
        view.key = os.urandom(32)
        ok = view.get("/api/v1/soc-evaluation", dict(snapshot="S1", profile="P1", kind="multi-ip-impact"))
        self.assertEqual(ok[0], 200)
        self.assertEqual(len({r["ip"] for r in ok[1]["data"]["records"] if r["stage"] == "rtl"}), 4)
        self.assertEqual(view.get("/api/v1/soc-evaluation", dict(snapshot="S1", profile="P1", kind="x"))[0], 400)
        self.assertEqual(view.get("/api/v1/soc-evaluation", dict(snapshot="S1", profile="P1"))[0], 400)
        self.assertEqual(view.get("/api/v1/soc-evaluation", dict(snapshot="OLD", profile="P1", kind="multi-ip-impact"))[0], 409)
        self.assertEqual(view.get("/api/v1/soc-evaluation", dict(snapshot="S1", profile="P2", kind="multi-ip-impact"))[0], 409)


if __name__ == "__main__":
    unittest.main()
