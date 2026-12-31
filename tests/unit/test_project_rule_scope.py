import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import project_rule_scope as prs

CASES = json.loads((ROOT / "tests/contracts/project-rule-acceptance-vectors.json").read_text("utf8"))["cases"]
NOW = "2030-01-01T00:00:00Z"


def pack(rev, digest, **kw):
    kw.setdefault('profiles', ['A'])
    return dict(packId="team.fifo", revision=rev, digest=digest, project="P1", state="approved", **kw)


class Vectors(unittest.TestCase):
    def test_vectors(self):
        n = 0
        for c in CASES:
            i, e = c["input"], c["expected"]
            if c["kind"] == "selector":
                r = prs.select_targets(i["profile"], i["instances"], i["allowedProfile"], i["instance"])
                if "targets" in e:
                    self.assertEqual(r["targets"], e["targets"], c["id"])
                if "status" in e:
                    self.assertEqual(r["status"], e["status"], c["id"])
            elif c["kind"] == "override":
                self.assertEqual(prs.check_override(i["locked"], i["parentDigest"], i["overrideParentDigest"],
                                                    i["approved"], i["subset"]), e["status"], c["id"])
            elif c["kind"] == "waiver":
                s = {"k": 1}
                w = {"approved": i["approved"], "scope": s if i["sameScope"] else {"k": 2}, "expiry": i["expiry"]}
                st = prs.waiver_state(w, s, i["checkedAt"])
                self.assertEqual((i["assessment"], st, prs.gate(i["assessment"], st)),
                                 (e["assessment"], e["waiverState"], e["gate"]), c["id"])
            elif c["kind"] == "freshness":
                self.assertEqual(prs.freshness(i["old"], i["current"])["freshness"], e["freshness"], c["id"])
            else:
                continue
            n += 1
        self.assertEqual(n, 8)


class Resolve(unittest.TestCase):
    def test_missing_scope_and_duplicate_pins_never_apply(self):
        unscoped = pack(1, 'd')
        unscoped.pop('profiles')
        result = prs.resolve_packs([unscoped], {'team.fifo': 'd'}, 'P1', 'A', NOW)
        self.assertEqual(result[0]['status'], 'unknown_scope')
        scoped = pack(1, 'd')
        result = prs.resolve_packs([scoped, dict(scoped)], {'team.fifo': 'd'}, 'P1', 'A', NOW)
        self.assertEqual([r['status'] for r in result], ['duplicate_pack', 'duplicate_pack'])
    def test_foreign_project_records_do_not_bind_or_conflict(self):
        pin = dict(packId='shared', revision=1, digest='d')
        local = dict(pin, project='P', profiles=['A'], state='approved', parents=[])
        foreign = dict(local, project='Q')
        result = prs.resolve_pack_graph([foreign, local], [pin], 'P', 'A')
        self.assertEqual(result['status'], 'resolved')
        self.assertEqual(prs.resolve_pack_graph([foreign], [pin], 'P', 'A')['status'], 'blocked')
        inv = dict(project='P', profile='A', snapshot='S', complete=True,
                   instances=[dict(path='top.f', moduleRef='fifo', project='Q')])
        result = prs.resolve_targets(dict(moduleRefs=['fifo']), inv, project='P', profile='A', snapshot='S')
        self.assertEqual(result, dict(status='unknown_scope', targets=[]))

    def test_pinned_inventory_selector_does_not_widen_unknown_scope(self):
        inv = dict(project='P1', profile='A', snapshot='s1', complete=True, instances=[
            dict(path='top.f0', moduleRef='fifo', role='rx'), dict(path='top.f1', moduleRef='fifo', role='tx')])
        ctx = dict(project='P1', profile='A', snapshot='s1')
        result = prs.resolve_targets(dict(moduleRefs=['fifo'], roles=['rx']), inv, **ctx)
        self.assertEqual([t['path'] for t in result['targets']], ['top.f0'])
        self.assertEqual(prs.resolve_targets(dict(profiles=['B'], moduleRefs=['fifo']), inv, **ctx)['status'], 'no_targets')
        inv['instances'][1].pop('role')
        self.assertEqual(prs.resolve_targets(dict(roles=['rx']), inv, **ctx)['status'], 'unknown_scope')
        self.assertEqual(prs.resolve_targets(dict(roles=['rx']), inv, **dict(ctx, snapshot='old'))['targets'], [])
        self.assertEqual(prs.resolve_targets(dict(profiles=['A']), inv, **ctx)['status'], 'unknown_scope')

    def test_pinned_parent_graph_blocks_cycles_and_diamond_versions(self):
        def pin(name, rev=1):
            return dict(packId=name, revision=rev, digest=name + str(rev))

        def node(name, parents=(), rev=1, project='P1'):
            return dict(pin(name, rev), project=project, profiles=['A'], state='approved', parents=list(parents))

        root = node('root', [pin('left'), pin('right')])
        packs = [root, node('left', [pin('base')]), node('right', [pin('base')]), node('base')]
        resolved = prs.resolve_pack_graph(packs, [pin('root')], 'P1', 'A')
        self.assertEqual(resolved['status'], 'resolved')
        self.assertEqual([p['packId'] for p in resolved['packs']], ['base', 'left', 'right', 'root'])
        packs[-1]['parents'] = [pin('root')]
        self.assertIn('inheritance_cycle:root', prs.resolve_pack_graph(packs, [pin('root')], 'P1', 'A')['errors'])
        packs[-1]['parents'] = []
        packs[2]['parents'] = [pin('base', 2)]
        packs.append(node('base', rev=2))
        conflict = prs.resolve_pack_graph(packs, [pin('root')], 'P1', 'A')
        self.assertEqual(conflict['packs'], [])
        self.assertIn('revision_conflict:base', conflict['errors'])
        self.assertEqual(prs.resolve_pack_graph(packs, [pin('root')], 'OTHER', 'A')['status'], 'blocked')

    def test_exact_revision_and_profile_are_required_for_a_pin(self):
        packs = [dict(pack(1, "same"), profiles=["A"]), dict(pack(2, "same"), profiles=["A"]),
                 dict(pack(3, "other"), profiles=["B"])]
        ambiguous = prs.resolve_packs(packs, {"team.fifo": "same"}, "P1", "A", NOW)
        self.assertEqual([p["status"] for p in ambiguous],
                         ["version_ambiguous", "version_ambiguous", "out_of_scope"])
        pinned = prs.resolve_packs(packs, {"team.fifo": {"revision": 2, "digest": "same"}}, "P1", "A", NOW)
        self.assertEqual([p["status"] for p in pinned], ["version_mismatch", "applied", "out_of_scope"])

    def test_conflicting_content_and_unknown_profile_never_apply(self):
        packs = [pack(1, "one"), pack(1, "two"), dict(pack(2, "three"), profiles=None)]
        result = prs.resolve_packs(packs, {"team.fifo": {"revision": 1, "digest": "one"}}, "P1", "A", NOW)
        self.assertEqual([p["status"] for p in result], ["revision_conflict", "revision_conflict", "unknown_scope"])

    def test_waiver_cannot_apply_to_another_project_or_revision(self):
        scope = {"project": "P1", "profile": "A", "revision": 1, "digest": "old"}
        waiver = dict(approved=True, scope=scope, expiry="2030-06-01T00:00:00Z")
        packs = [pack(1, "old", waiver=waiver), dict(pack(2, "new", waiver=waiver), project="P2")]
        result = prs.resolve_packs(packs, {"team.fifo": {"revision": 2, "digest": "new"}}, "P1", "A", NOW)
        self.assertEqual([p["status"] for p in result], ["version_mismatch", "out_of_scope"])
        self.assertEqual([p["waiverState"] for p in result], ["scope_mismatch", "scope_mismatch"])

    def test_waiver_is_bound_to_revision_even_with_identical_digest(self):
        scope = {"project": "P1", "profile": "A", "revision": 1, "digest": "same"}
        waiver = dict(approved=True, scope=scope, expiry="2030-06-01T00:00:00Z")
        result = prs.resolve_packs([pack(2, "same", waiver=waiver)],
                                   {"team.fifo": {"revision": 2, "digest": "same"}}, "P1", "A", NOW)
        self.assertEqual(result[0]["status"], "applied")
        self.assertEqual(result[0]["waiverState"], "scope_mismatch")

    def test_versions_and_projects(self):
        packs = [pack(1, "d1"), pack(2, "d2"), dict(pack(2, "d2"), project="P2")]
        r = prs.resolve_packs(packs, {"team.fifo": "d2"}, "P1", "A", NOW)
        self.assertEqual([x["status"] for x in r], ["version_mismatch", "applied", "out_of_scope"])

    def test_unadopted_and_unapproved(self):
        r = prs.resolve_packs([pack(1, "d1"), dict(pack(2, "d2"), state="draft")], {}, "P1", "A", NOW)
        self.assertEqual([x["status"] for x in r], ["not_adopted", "not_approved"])

    def test_waiver_scope_and_expiry(self):
        s = {"project": "P1", "profile": "A", "revision": 1, "digest": "d1"}
        w = dict(approved=True, scope=s, expiry="2030-06-01T00:00:00Z")
        ad = {"team.fifo": "d1"}
        r = prs.resolve_packs([pack(1, "d1", waiver=w)], ad, "P1", "A", NOW)
        self.assertEqual(r[0]["waiverState"], "active")
        r = prs.resolve_packs([pack(1, "d1", waiver=w)], ad, "P1", "B", NOW)
        self.assertEqual(r[0]["waiverState"], "scope_mismatch")
        r = prs.resolve_packs([pack(1, "d1", waiver=w)], ad, "P1", "A", "2030-06-01T00:00:00Z")
        self.assertEqual(r[0]["waiverState"], "expired")
        with self.assertRaises(ValueError):
            prs.waiver_state(w, s, "2030-01-01T00:00:00")


class MissingEvidenceTest(unittest.TestCase):
    def test_missing_identity_and_truthy_approvals_do_not_pass(self):
        self.assertEqual(prs.freshness({}, {})["freshness"], "stale")
        self.assertEqual(prs.waiver_state({"approved": "false"}, {}, NOW), "none")
        self.assertEqual(prs.check_override(False, "a", "a", "false", True), "override_unapproved")
        self.assertEqual(prs.check_override(False, None, None, True, True), "override_parent_mismatch")


if __name__ == "__main__":
    unittest.main()
