from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from soc_exploration import generate_candidates, evaluate, plan_targets, obligation_groups
from exploration_status import reevaluation_diff


def contract():
    return dict(
        profileRef="P1", snapshotRef="S1",
        ipBindings=[dict(instanceRef=i, versionDigest="v1") for i in ("A", "B", "C")],
        operations=[dict(instanceRef="A", operationRef="DMA"), dict(instanceRef="B", operationRef="TX"),
                    dict(instanceRef="C", operationRef="RX")],
        sharedResources=[dict(id="BUS", users=["A", "B", "C"])],
        boundaries=[dict(id="RB1", fromRef="A", toRef="B", kind="reset")],
        addressRegions=[dict(id="RA", instanceRef="A", base=0, size=16), dict(id="RB", instanceRef="B", base=8, size=16),
                        dict(id="RC", instanceRef="C", base=100, size=4), dict(id="RC2", instanceRef="C", base=104, size=4)],
        backpressureLinks=[dict(id="L1", producerRef="A", consumerRef="B")],
        interruptRoutes=[dict(sourceRef="A", target="INTC", line="IRQ0"), dict(sourceRef="B", target="INTC", line="IRQ0"),
                         dict(sourceRef="C", target="INTC", line="IRQ1")],
        configurations=[dict(instanceRef="A", peerRef="B", variants=["w32", "w64"])],
        obligationRefs={"concurrent_operation": "OB1", "shared_resource": "OB2", "reset_power_boundary": "OB3",
                        "address_overlap": "OB4", "backpressure_propagation": "OB5", "irq_conflict": "OB6",
                        "configuration_difference": "OB7"})


class SocExplorationTest(unittest.TestCase):
    def test_irq_lines_are_scoped_to_controller_and_drafts_are_individual(self):
        c = contract()
        c["interruptRoutes"][1]["target"] = "OTHER_INTC"
        candidates = generate_candidates(c)
        self.assertFalse(any(x["category"] == "irq_conflict" for x in candidates))
        report = evaluate(c)
        drafts = report["obligationDrafts"]
        self.assertEqual(len({d["id"] for d in drafts}), len(candidates))
        self.assertTrue(all(d["reviewState"] == "draft" and d["expected"] == "unknown" for d in drafts))

    def test_old_candidate_list_and_truncated_plan_cannot_complete(self):
        c = contract()
        old = generate_candidates(c)
        results = {x['id']: dict(status='reviewed', digest=x['digest'], profileRef='P1') for x in old}
        changed = deepcopy(c)
        changed['ipBindings'][0]['versionDigest'] = 'new'
        self.assertTrue(any(r['state'] == 'stale' for r in evaluate(changed, old, results)['rows']))
        self.assertNotEqual(evaluate(c, old[:1], results={k: v for k, v in results.items() if k == old[0]['id']})
                            ['completion']['state'], 'reviewed')

    def test_all_categories_generated_individually(self):
        cands = generate_candidates(contract())
        cats = {}
        for c in cands:
            cats[c["category"]] = cats.get(c["category"], 0) + 1
            self.assertGreaterEqual(len(c["ipRefs"]), 2)
        self.assertEqual(cats, dict(concurrent_operation=3, shared_resource=3, reset_power_boundary=1,
                                    address_overlap=5, backpressure_propagation=1, irq_conflict=1,
                                    configuration_difference=1))
        self.assertEqual(len({c["id"] for c in cands}), len(cands))
        self.assertEqual(cands, generate_candidates(contract()))

    def test_address_relation_is_recorded_not_used_to_exclude(self):
        rel = {"".join(c["evidence"]["regionRefs"]): c["evidence"]["rangeRelation"]
               for c in generate_candidates(contract()) if c["category"] == "address_overlap"}
        self.assertEqual(rel["RARB"], "overlap")
        self.assertEqual(rel["RARC"], "disjoint")
        self.assertTrue(all(r["state"] == "unexplored" for r in evaluate(contract())["rows"]))

    def test_unexplored_vs_not_applicable_and_obligation_mapping(self):
        c = contract()
        cands = generate_candidates(c)
        ev = evaluate(c, cands, exclusions={cands[0]["id"]: "IP absent in this configuration"})
        self.assertEqual(ev["counts"]["not_applicable"], 1)
        self.assertEqual(ev["counts"]["unexplored"], len(cands) - 1)
        self.assertNotEqual(ev["completion"]["state"], "reviewed")
        self.assertEqual(sum(map(len, obligation_groups(ev["rows"]).values())), len(cands))
        self.assertFalse(ev["socPass"])

    def test_exclusion_needs_reason_and_known_id(self):
        c = contract()
        cid = generate_candidates(c)[0]["id"]
        for bad in ("", "  ", None):
            with self.assertRaises(ValueError):
                evaluate(c, exclusions={cid: bad})
        with self.assertRaises(ValueError):
            evaluate(c, exclusions={"nope": "x"})
        with self.assertRaises(ValueError):
            evaluate(c, results={cid: dict(status="reviewed")}, exclusions={cid: "r"})

    def test_undefined_data_is_unknown_not_decided(self):
        c = contract()
        c["addressRegions"][2]["size"] = None
        c["configurations"][0]["variants"] = ["w32"]
        c["boundaries"][0]["kind"] = "clock"
        del c["obligationRefs"]["irq_conflict"]
        ev = evaluate(c)
        by_cat = {}
        for r in ev["rows"]:
            by_cat.setdefault(r["category"], set()).add(r["state"])
        self.assertEqual(by_cat["address_overlap"], {"unknown", "unexplored"})
        self.assertEqual(by_cat["configuration_difference"], {"unknown"})
        self.assertEqual(by_cat["reset_power_boundary"], {"unknown"})
        self.assertEqual(by_cat["irq_conflict"], {"unknown"})
        self.assertNotEqual(ev["completion"]["state"], "evaluated")

    def test_invalid_references(self):
        for mutate in (lambda c: c["sharedResources"][0]["users"].append("Z"),
                       lambda c: c["backpressureLinks"][0].update(consumerRef="A"),
                       lambda c: c["ipBindings"].append(dict(instanceRef="A")),
                       lambda c: c.update(profileRef=""),
                       lambda c: c["addressRegions"].append(dict(id="RA", instanceRef="A"))):
            c = contract()
            mutate(c)
            with self.assertRaises(ValueError):
                generate_candidates(c)

    def test_profile_and_version_change_makes_results_stale(self):
        c = contract()
        cands = generate_candidates(c)
        results = {x["id"]: dict(status="reviewed", digest=x["digest"], profileRef="P1") for x in cands}
        self.assertEqual(evaluate(c, cands, results)["completion"]["state"], "reviewed")
        c2 = deepcopy(c)
        c2["ipBindings"][0]["versionDigest"] = "v2"
        new = generate_candidates(c2)
        ev = evaluate(c2, new, results)
        self.assertTrue(any(r["state"] == "stale" for r in ev["rows"]))
        self.assertNotEqual(ev["completion"]["state"], "reviewed")
        c3 = deepcopy(c)
        c3["profileRef"] = "P2"
        self.assertEqual({r["state"] for r in evaluate(c3, generate_candidates(c3), results)["rows"]}, {"stale"})
        diff = reevaluation_diff(plan_targets(cands), plan_targets(new),
                                 {k: dict(status="reviewed", digest=v) for k, v in plan_targets(cands).items()})
        self.assertTrue(diff["changed"] or diff["added"] or diff["removed"])


class RegistrationTest(unittest.TestCase):
    def test_registers_in_decision_table_and_maps_to_09(self):
        from decision_table import soc_candidate_rows
        from coverage_report import map_soc_candidates_to_obligations
        c = contract()
        cands = generate_candidates(c)
        ev = evaluate(c, cands, exclusions={cands[0]["id"]: "absent"})
        rows, regs = soc_candidate_rows("T1", "P1", ev["rows"])
        self.assertEqual(set(regs), {r["candidateId"] for r in ev["rows"] if r["state"] == "unexplored"})
        self.assertNotIn(cands[0]["id"], regs)
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        self.assertTrue(all(r["verified"] is False and r["specificationState"] == "unknown" for r in rows))
        known = {"OB%d" % i for i in range(1, 8)}
        result = map_soc_candidates_to_obligations(regs, ev["rows"], known)
        self.assertEqual(result["counts"]["mapped"], len(regs))
        self.assertEqual((result["counts"]["evaluated"], result["counts"]["passed"]), (0, 0))

    def test_unknown_and_stale_handling(self):
        from decision_table import soc_candidate_rows
        c = contract()
        c["addressRegions"][2]["size"] = None
        cands = generate_candidates(c)
        results = {x["id"]: dict(status="reviewed", digest="old", profileRef="P1") for x in cands[:2]}
        ev = evaluate(c, cands, results)
        _, regs = soc_candidate_rows("T1", "P1", ev["rows"])
        states = {r["candidateId"]: r["state"] for r in ev["rows"]}
        self.assertEqual({states[i] for i in regs}, {"unexplored", "stale"})
        self.assertIn("unknown", states.values())
        self.assertFalse(any(states[i] == "unknown" for i in regs))

    def test_dangling_obligation_and_unevaluated_registration(self):
        from decision_table import soc_candidate_rows
        from coverage_report import map_soc_candidates_to_obligations
        ev = evaluate(contract())
        _, regs = soc_candidate_rows("T1", "P1", ev["rows"])
        self.assertEqual(map_soc_candidates_to_obligations(regs, ev["rows"], set())["counts"]["mapped"], 0)
        c = contract()
        del c["obligationRefs"]["irq_conflict"]
        ev2 = evaluate(c)
        _, regs2 = soc_candidate_rows("T1", "P1", ev2["rows"])
        self.assertTrue(all(r["state"] != "unexplored" for r in ev2["rows"] if r["category"] == "irq_conflict"))
        with self.assertRaises(ValueError):
            map_soc_candidates_to_obligations({"SOCX-none": "row"}, ev["rows"], {"OB1"})


if __name__ == "__main__":
    unittest.main()
