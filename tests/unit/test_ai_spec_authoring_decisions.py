import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ai_spec_authoring as authoring


def decision(status="open"):
    d = dict(id="D1", question="Accept a write while full?", alternatives=["reject", "allow"],
             affectedRequirementRefs=["R1"], affectedCaseRefs=["C1"], status=status)
    if status == "decided":
        d["decisionActor"] = dict(kind="designer", id="reviewer")
        d["rationale"] = "Keep the existing rule"
    return d


class DecisionRegisterTest(unittest.TestCase):
    def test_manifest_inventory_cannot_omit_or_change_units(self):
        from sael.ai.authoring_inventory import inventory
        manifest = inventory([dict(id='spec1', lines=['Requirement one']),
                              dict(id='spec2', lines=['Requirement two'])],
                             snapshot_id='s', profile_id='p')
        units = manifest['units']
        self.assertGreater(len(units), 1)
        result = authoring.evaluate_harness({}, units[:1], [], snapshot_id='s', profile_id='p',
                                            source_manifest=manifest)
        self.assertFalse(result['inventory']['complete'])
        self.assertTrue(result['inventory']['missingInventory'])
        changed = [dict(u) for u in units]
        changed[0]['digest'] = 'changed'
        result = authoring.evaluate_harness({}, changed, [], snapshot_id='s', profile_id='p',
                                            source_manifest=manifest)
        self.assertFalse(result['inventory']['complete'])
        self.assertEqual(result['inventory']['mismatched'], [units[0]['id']])

    def test_shared_decision_is_not_counted_twice_and_conflicts_are_retained(self):
        r = authoring.decision_register({"scope": {"decisions": [decision()]},
                                         "normal": {"decisions": [decision()]}})
        self.assertEqual(r["unresolved"], ["D1"])
        self.assertEqual(r["entries"]["D1"]["chapterRefs"], ["scope", "normal"])
        conflict = authoring.decision_register({"scope": {"decisions": [decision()]},
                                                "normal": {"decisions": [decision("decided")]}})
        self.assertEqual(conflict["conflicts"], ["D1"])
        self.assertFalse(conflict["complete"])

    def test_ai_or_missing_actor_cannot_resolve_a_decision(self):
        for actor in (None, dict(kind="ai", id="model")):
            d = dict(decision("decided"), decisionActor=actor)
            r = authoring.decision_register({"normal": {"decisions": [d]}})
            self.assertFalse(r["complete"])
            self.assertTrue(r["diagnostics"])
        with self.assertRaises(ValueError):
            authoring.transition_decision(decision(), "proposed", actor=dict(kind="ai", id="model"))

    def test_approved_chapters_with_open_or_deferred_decisions_are_incomplete(self):
        p = dict(id="P", revision=1, snapshotId="s", profileId="p", componentRef="C",
                 sourceManifestRef="M", chapterTemplateVersion=authoring.TEMPLATE_VERSION,
                 terminologyDigest="d", taskRefs=[])
        units = [dict(id="u", fetched=True)]
        chapters = {k: dict(state="approved", reviewActor=dict(kind="designer", id="u"),
                            items={name: dict(status="confirmed", sourceUnitRefs=["u"]) for name in names})
                    for k, names in authoring.CHAPTER_TEMPLATE.items()}
        self.assertTrue(authoring.plan_completion(p, chapters, source_units=units)["complete"])
        for status in ("open", "proposed", "deferred"):
            chapters["normal"]["decisions"] = [decision(status)]
            self.assertFalse(authoring.plan_completion(p, chapters, source_units=units)["complete"])
        chapters["normal"]["decisions"] = [decision("decided")]
        self.assertTrue(authoring.plan_completion(p, chapters, source_units=units)["complete"])


if __name__ == "__main__":
    unittest.main()
