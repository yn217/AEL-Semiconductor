from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from interaction_cases import (validate_interaction, interaction_diagnostics, sequence_diagnostics,
                               classify_interaction_pairs, event_order, expectation_events, evaluate_sync_fifo_pair)


class InteractionTest(unittest.TestCase):
    def test_fifo_pair_cli_uses_explicit_bindings_without_writing(self):
        from sael.cli.main import execute, parse
        ops, case = deepcopy(self.ops), deepcopy(self.case)
        for op in ops.values():
            op['phases'][0]['kind'] = 'request'
        for occurrence in case['occurrences']:
            occurrence['resourceLabel'] = 'a'
        data = dict(case=case, operations=ops, operationKinds={'READ': 'read_request', 'WRITE': 'write_request'},
                    initialOccupancies={'a': 8}, depth=8)
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'project'
            shutil.copytree(Path(__file__).resolve().parents[2] / 'examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            path = project / 'fifo-pair.json'
            path.write_text(json.dumps(data), encoding='utf8')
            before = path.read_bytes()
            result, status = execute(parse(['--project', str(project), 'fifo-pair-preview', '--input', path.name]))
            self.assertEqual(status, 0)
            self.assertTrue(result['candidateOnly'])
            self.assertEqual([(r['pre'], r['post']) for r in result['data']['rows']], [(8, 7), (7, 8)])
            self.assertEqual(path.read_bytes(), before)

    def test_fifo_pair_same_edge_next_edge_and_distinct_resources(self):
        ops, case = deepcopy(self.ops), deepcopy(self.case)
        for op in ops.values():
            op['phases'][0]['kind'] = 'request'
        for occurrence, resource, transaction in zip(case['occurrences'], ('a', 'a'), ('R', 'W')):
            occurrence.update(resourceLabel=resource, transactionLabel=transaction)
        case['occurrences'][1]['stepRef'] = 'S0'
        case['relations'] = []
        evaluate = lambda c, initial: evaluate_sync_fifo_pair(c, ops, operation_kinds={'READ': 'read_request',
            'WRITE': 'write_request'}, initial_occupancies=initial, depth=8)
        simultaneous = evaluate(case, {'a': 8})
        self.assertEqual(simultaneous['transaction'], 'distinct')
        self.assertEqual([(r['pre'], r['post'], r['writeAccept'], r['readAccept']) for r in simultaneous['rows']],
                         [(8, 7, False, True)])
        case['occurrences'][1]['stepRef'] = 'S1'
        sequential = evaluate(case, {'a': 8})
        self.assertEqual([(r['pre'], r['post']) for r in sequential['rows']], [(8, 7), (7, 8)])
        case['occurrences'][1]['resourceLabel'] = 'b'
        case['resourceRelations'] = [dict(leftLabel='a', rightLabel='b', kind='distinct')]
        separate = evaluate(case, {'a': 8, 'b': 0})
        self.assertEqual(separate['resource'], 'distinct')
        self.assertEqual([(r['pre'], r['post']) for r in separate['rows']], [(8, 7), (0, 1)])
        case['resourceRelations'] = []
        self.assertEqual(evaluate(case, {'a': 8, 'b': 0})['status'], 'unknown')

    def test_pair_distinguishes_sampling_phases_on_the_same_edge(self):
        case = deepcopy(self.case)
        case['occurrences'][1]['stepRef'] = 'S0'
        case['relations'] = []
        self.ops['READ']['phases'][0]['samplingPhase'] = 'pre'
        self.ops['WRITE']['phases'][0]['samplingPhase'] = 'post'
        pair = classify_interaction_pairs(case, self.ops)['pairs'][0]
        self.assertEqual(pair['edgeRelation'], 'same_edge')
        self.assertEqual(pair['sampleOrder']['order'], 'before')
        del self.ops['WRITE']['phases'][0]['samplingPhase']
        self.assertEqual(classify_interaction_pairs(case, self.ops)['pairs'][0]['sampleOrder']['order'], 'unknown')

    def setUp(self):
        self.ops = {"WRITE": {"phases": [dict(id="accept", domainRef="CLK")]},
                    "READ": {"phases": [dict(id="accept", domainRef="CLK")]}}
        self.case = dict(steps=[dict(id="S0", edge=0, domainRef="CLK"),
                                dict(id="S1", edge=1, domainRef="CLK")],
            occurrences=[dict(id="A", operationId="READ", phaseId="accept", stepRef="S0"),
                         dict(id="B", operationId="WRITE", phaseId="accept", stepRef="S1")],
            relations=[dict(kind="before", domainRef="CLK", **{"from": "A", "to": "B"},
                            minOffset=1, maxOffset=1)],
            resourceBindings=[dict(label=x) for x in ("a", "b", "c")],
            resourceRelations=[], expectations=[dict(id="E1", stepRef="S1")])

    def test_read_then_write(self):
        self.assertFalse(validate_interaction(self.case, self.ops)["behaviorVerified"])

    def test_same_edge_and_domain_are_checked(self):
        case = deepcopy(self.case)
        case["relations"][0].update(kind="same_edge", minOffset=0, maxOffset=0)
        with self.assertRaises(ValueError):
            validate_interaction(case, self.ops)
        self.ops["WRITE"]["phases"][0]["domainRef"] = "OTHER"
        with self.assertRaises(ValueError):
            validate_interaction(self.case, self.ops)

    def test_edges_of_different_domains_are_never_treated_as_simultaneous(self):
        """OPC-D03 / OPC-AT-09: equal edge numbers in different clock domains say nothing about timing."""
        ops = {"WRITE": {"phases": [dict(id="accept", domainRef="WCLK")]},
               "READ": {"phases": [dict(id="accept", domainRef="RCLK")]}}
        case = dict(steps=[dict(id="S0", edge=0, domainRef="RCLK"), dict(id="S1", edge=0, domainRef="WCLK")],
                    occurrences=[dict(id="A", operationId="READ", phaseId="accept", stepRef="S0"),
                                 dict(id="B", operationId="WRITE", phaseId="accept", stepRef="S1")],
                    relations=[], resourceBindings=[], resourceRelations=[], expectations=[])
        # Without a relation the two occurrences are merely unrelated: structurally valid, nothing implied.
        self.assertFalse(validate_interaction(case, ops)["behaviorVerified"])
        # Each shape is otherwise valid (before: S1 is one edge later), so only the domain can be at fault.
        shapes = (("same_edge", 0, dict(minOffset=0, maxOffset=0)), ("before", 1, dict(minOffset=1, maxOffset=1)))
        for kind, second_edge, extra in shapes:
            steps = [dict(id="S0", edge=0, domainRef="RCLK"), dict(id="S1", edge=second_edge, domainRef="WCLK")]
            for domain in ("RCLK", "WCLK"):
                relation = dict(kind=kind, domainRef=domain, **{"from": "A", "to": "B"}, **extra)
                with self.subTest(kind=kind, domain=domain), self.assertRaisesRegex(ValueError, "shared domain"):
                    validate_interaction(dict(case, steps=steps, relations=[relation]), ops)
        # Control: the same `before` shape inside one domain is accepted.
        ops["WRITE"]["phases"][0]["domainRef"] = "RCLK"
        same = [dict(id="S0", edge=0, domainRef="RCLK"), dict(id="S1", edge=1, domainRef="RCLK")]
        relation = dict(kind="before", domainRef="RCLK", **{"from": "A", "to": "B"}, minOffset=1, maxOffset=1)
        self.assertEqual(validate_interaction(dict(case, steps=same, relations=[relation]), ops)["status"],
                         "structurally_valid")

    def test_pairs_separate_time_domain_from_resource_and_flag_three_or_more(self):
        """REM-035 / OPC-AT-09: hand-written finite oracle for 3 occurrences over 2 domains."""
        ops = {"W": {"phases": [dict(id="p", domainRef="WCLK")]},
               "R": {"phases": [dict(id="p", domainRef="RCLK")]}}
        steps = [dict(id="S0", edge=0, domainRef="WCLK"), dict(id="S1", edge=0, domainRef="WCLK"),
                 dict(id="S2", edge=0, domainRef="RCLK")]
        # Distinct steps needed per domain edge: W occurrences use S0 and a second WCLK edge.
        steps[1]["edge"] = 1
        occ = [dict(id="A", operationId="W", phaseId="p", stepRef="S0", resourceLabel="a"),
               dict(id="B", operationId="W", phaseId="p", stepRef="S1", resourceLabel="b"),
               dict(id="C", operationId="R", phaseId="p", stepRef="S2", resourceLabel="c")]
        case = dict(steps=steps, occurrences=occ, relations=[],
                    resourceBindings=[dict(label=x) for x in "abcd"],
                    resourceRelations=[dict(leftLabel="a", rightLabel="c", kind="same"),
                                       dict(leftLabel="b", rightLabel="c", kind="distinct")],
                    expectations=[])
        result = classify_interaction_pairs(case, ops)
        got = {tuple(p["occurrences"]): (p["timing"], p["resource"]) for p in result["pairs"]}
        self.assertEqual(got, {("A", "B"): ("same_domain", "distinct"),
                               ("A", "C"): ("cross_domain_unexpanded", "same"),
                               ("B", "C"): ("cross_domain_unexpanded", "distinct")})
        self.assertEqual(result["expansion"], "three_or_more_unexpanded")
        self.assertFalse(result["behaviorVerified"])
        # Unrelated resources stay unknown; missing label is unbound; two occurrences are a plain pair.
        case["resourceRelations"] = []
        del case["occurrences"][1]["resourceLabel"], case["occurrences"][2]
        result = classify_interaction_pairs(case, ops)
        self.assertEqual(result["expansion"], "pair")
        self.assertEqual(result["pairs"][0]["resource"], "unbound")
        case["occurrences"][1]["resourceLabel"] = "d"
        self.assertEqual(classify_interaction_pairs(case, ops)["pairs"][0]["resource"], "unknown")
        # Invalid cases are still rejected before classification.
        case["resourceRelations"] = [dict(leftLabel="a", rightLabel="zz", kind="same")]
        with self.assertRaises(ValueError):
            classify_interaction_pairs(case, ops)

    def test_event_order_separates_phase_and_next_edge(self):
        ev = lambda d, e, p: dict(domainRef=d, edge=e, phase=p)
        self.assertEqual(event_order(ev('C', 3, 'pre'), ev('C', 3, 'sample'))['order'], 'before')
        self.assertEqual(event_order(ev('C', 3, 'post'), ev('C', 3, 'sample'))['order'], 'after')
        self.assertEqual(event_order(ev('C', 3, 'sample'), ev('C', 3, 'sample'))['order'], 'same')
        nxt = event_order(ev('C', 3, 'post'), ev('C', 4, 'pre'))
        self.assertEqual((nxt['order'], nxt['sameEdge'], nxt['edgeDelta']), ('before', False, 1))
        self.assertEqual(event_order(ev('A', 0, 'pre'), ev('B', 0, 'pre'))['order'], 'unknown')

    def test_event_order_rejects_malformed_events(self):
        good = dict(domainRef='C', edge=0, phase='pre')
        for bad in (dict(good, phase='delta'), dict(good, edge=-1), dict(good, edge=True),
                    dict(good, domainRef=''), dict(good, phase=None)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                event_order(good, bad)

    def test_expectation_events_use_step_edge_and_skip_phaseless(self):
        steps = [dict(id='S0', edge=2, domainRef='C')]
        events = expectation_events(steps, [dict(id='E1', stepRef='S0', phase='post'),
                                            dict(id='E2', stepRef='S0')])
        self.assertEqual(events, {'E1': dict(domainRef='C', edge=2, phase='post')})
        with self.assertRaises(ValueError):
            expectation_events(steps, [dict(id='E3', stepRef='nope', phase='pre')])

    def test_resource_contradiction_is_transitive(self):
        self.case["resourceRelations"] = [
            dict(leftLabel="a", rightLabel="b", kind="same"),
            dict(leftLabel="b", rightLabel="c", kind="same"),
            dict(leftLabel="a", rightLabel="c", kind="distinct")]
        with self.assertRaises(ValueError):
            validate_interaction(self.case, self.ops)

    def test_resource_labels_and_relation_kinds_are_checked(self):
        case = deepcopy(self.case)
        case['occurrences'][0]['resourceLabel'] = 'missing'
        with self.assertRaisesRegex(ValueError, 'Unknown resource label'):
            validate_interaction(case, self.ops)
        case['occurrences'][0]['resourceLabel'] = 'a'
        case['resourceRelations'] = [dict(leftLabel='a', rightLabel='b', kind='maybe')]
        with self.assertRaisesRegex(ValueError, 'Unsupported resource relation'):
            validate_interaction(case, self.ops)
        case['resourceRelations'] = []
        case['resourceBindings'].append(dict(label='a'))
        with self.assertRaisesRegex(ValueError, 'Duplicate resource label'):
            validate_interaction(case, self.ops)

    def test_long_resource_equivalence_chain_detects_conflict(self):
        case = deepcopy(self.case)
        labels = [f'R{i}' for i in range(5000)]
        case['resourceBindings'] = [dict(label=label) for label in labels]
        case['resourceRelations'] = [
            dict(kind='same', leftLabel=a, rightLabel=b) for a, b in zip(labels, labels[1:])]
        validate_interaction(case, self.ops)
        case['resourceRelations'].append(dict(kind='distinct', leftLabel=labels[0], rightLabel=labels[-1]))
        with self.assertRaisesRegex(ValueError, 'Conflicting resource relations'):
            validate_interaction(case, self.ops)

    def test_interval_end_must_belong_to_same_operation_and_transaction(self):
        case = deepcopy(self.case)
        case['steps'].append(dict(id='S2', edge=2, domainRef='CLK'))
        case['occurrences'] += [
            dict(id='AE', operationId='READ', phaseId='accept', stepRef='S2', transactionRef='T1'),
            dict(id='BE', operationId='WRITE', phaseId='accept', stepRef='S2')]
        case['occurrences'][0]['transactionRef'] = 'T1'
        case['relations'] = [dict(kind='during', domainRef='CLK', **{'from': 'A', 'to': 'B'},
                                  fromEnd='AE', toEnd='BE')]
        validate_interaction(case, self.ops)
        for field, value in [('operationId', 'WRITE'), ('transactionRef', 'T2')]:
            changed = deepcopy(case)
            changed['occurrences'][2][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'Interval endpoints'):
                validate_interaction(changed, self.ops)

    def test_interval_geometry_rejects_disjoint_and_reversed_events(self):
        case = deepcopy(self.case)
        case["steps"] += [dict(id="S2", edge=2, domainRef="CLK"),
                          dict(id="S3", edge=3, domainRef="CLK")]
        case["occurrences"] += [dict(id="AE", operationId="READ", phaseId="accept", stepRef="S2"),
                                dict(id="BE", operationId="WRITE", phaseId="accept", stepRef="S3")]
        relation = dict(kind="during", domainRef="CLK", **{"from": "A", "to": "B"},
                        fromEnd="AE", toEnd="BE")
        case["relations"] = [relation]
        for kind in ("during", "overlap", "interrupted_by"):
            relation["kind"] = kind
            self.assertFalse(validate_interaction(case, self.ops)["behaviorVerified"])
        case["occurrences"][1]["stepRef"] = "S3"
        for kind in ("during", "overlap", "interrupted_by"):
            relation["kind"] = kind
            with self.assertRaises(ValueError):
                validate_interaction(case, self.ops)
        # Overlap is symmetric; during and interruption are directional.
        case["occurrences"][1]["stepRef"] = "S1"
        relation.update(kind="overlap", **{"from": "B", "to": "A"}, fromEnd="BE", toEnd="AE")
        validate_interaction(case, self.ops)
        relation["kind"] = "during"
        with self.assertRaises(ValueError):
            validate_interaction(case, self.ops)

    def test_interval_relation_without_end_reference_is_rejected(self):
        case = deepcopy(self.case)
        case["steps"].append(dict(id="S2", edge=2, domainRef="CLK"))
        case["occurrences"].append(dict(id="BE", operationId="WRITE", phaseId="accept", stepRef="S2"))
        for kind in ("during", "overlap", "interrupted_by"):
            with self.subTest(kind=kind):
                case["relations"] = [dict(kind=kind, domainRef="CLK", **{"from": "A", "to": "B"}, toEnd="BE")]
                with self.assertRaisesRegex(ValueError, "Missing interval end"):
                    validate_interaction(case, self.ops)

    def test_diagnostics_distinguish_missing_basis_and_literal_conflict(self):
        def observation(key, value, refs, phase='sample'):
            return dict(id=key, stepRef='S0', phase=phase, observable='accept',
                        value=value, sourceAnchorRefs=refs)
        rows = [observation('A', '0', ['ANC']), observation('B', '1', ['OLD']),
                observation('C', '', []), observation('D', '1', ['ANC'], 'post'),
                observation('E', '保持', ['ANC'])]
        findings = interaction_diagnostics(rows, {'ANC'})
        self.assertIn(dict(code='missing_value', expectationIds=['C']), findings)
        self.assertIn(dict(code='missing_basis', expectationIds=['C']), findings)
        self.assertIn(dict(code='unresolved_basis', expectationIds=['B']), findings)
        self.assertIn(dict(code='conflicting_literals', expectationIds=['A', 'B']), findings)
        self.assertEqual(len(findings), 4)

    def test_sequence_continuity_checks_only_adjacent_same_domain_integer_samples(self):
        steps = [dict(id='S0', domainRef='CLK', edge=0), dict(id='S1', domainRef='CLK', edge=1),
                 dict(id='S3', domainRef='CLK', edge=3), dict(id='T1', domainRef='OTHER', edge=1)]
        def observation(key, step, phase, value):
            return dict(id=key, stepRef=step, phase=phase, observable='occupancy', value=value)
        rows = [observation('A', 'S0', 'post', '7'), observation('B', 'S1', 'pre', '8'),
                observation('C', 'S3', 'pre', '1'), observation('D', 'T1', 'pre', '2'),
                observation('E', 'S1', 'pre', 'unknown')]
        self.assertEqual(sequence_diagnostics(steps, rows),
                         [dict(code='discontinuous_literals', expectationIds=['A', 'B'])])
        rows[1]['value'] = '07'
        self.assertEqual(sequence_diagnostics(steps, rows), [])

    def test_five_relation_categories_have_positive_and_negative_cases(self):
        """docs/34 §3 / OPC-AT-01: simultaneous, before/after, overlap, intervention, 3+ operations (candidate contract)."""
        def build(kind, b_step, ae="S2", be="S3", **extra):
            case = deepcopy(self.case)
            case["steps"] = [dict(id=f"S{i}", edge=i, domainRef="CLK") for i in range(4)]
            case["occurrences"][1]["stepRef"] = b_step
            case["occurrences"] += [dict(id="AE", operationId="READ", phaseId="accept", stepRef=ae),
                                    dict(id="BE", operationId="WRITE", phaseId="accept", stepRef=be)]
            case["relations"] = [dict(kind=kind, domainRef="CLK", **{"from": "A", "to": "B"}, **extra)]
            return case
        ok = lambda case: validate_interaction(case, self.ops)["status"] == "structurally_valid"
        ends = dict(fromEnd="AE", toEnd="BE")
        # Simultaneous: same edge only; one edge apart is "before", not simultaneous.
        same = dict(minOffset=0, maxOffset=0)
        self.assertTrue(ok(build("same_edge", "S0", **same)))
        with self.assertRaisesRegex(ValueError, "same-edge"):
            validate_interaction(build("same_edge", "S1", **same), self.ops)
        # Before/after: offset window must contain the actual edge distance; reversed order is rejected.
        self.assertTrue(ok(build("before", "S1", minOffset=1, maxOffset=2)))
        for step in ("S0", "S3"):
            with self.subTest(step=step), self.assertRaisesRegex(ValueError, "before offset"):
                validate_interaction(build("before", step, minOffset=1, maxOffset=2), self.ops)
        # Overlap (duplicate in progress): intervals must intersect.
        self.assertTrue(ok(build("overlap", "S1", **ends)))
        disjoint = build("overlap", "S2", ae="S0", be="S3", fromEnd="AE", toEnd="BE")
        with self.assertRaisesRegex(ValueError, "do not overlap"):
            validate_interaction(disjoint, self.ops)
        # Intervention: the second occurrence must fall inside the first interval.
        self.assertTrue(ok(build("interrupted_by", "S1", **ends)))
        with self.assertRaisesRegex(ValueError, "outside the first interval"):
            validate_interaction(build("interrupted_by", "S3", **ends), self.ops)
        # Three or more operations are flagged unexpanded; two are a plain pair.
        three = build("before", "S1", minOffset=1, maxOffset=1)
        three["occurrences"].append(dict(id="C", operationId="READ", phaseId="accept", stepRef="S2"))
        three["occurrences"] = [o for o in three["occurrences"] if o["id"] in ("A", "B", "C")]
        self.assertEqual(classify_interaction_pairs(three, self.ops)["expansion"], "three_or_more_unexpanded")
        self.assertEqual(len(classify_interaction_pairs(three, self.ops)["pairs"]), 3)
        two = build("before", "S1", minOffset=1, maxOffset=1)
        two["occurrences"] = two["occurrences"][:2]
        self.assertEqual(classify_interaction_pairs(two, self.ops)["expansion"], "pair")
        one = deepcopy(two)
        one["occurrences"] = one["occurrences"][:1]
        one["relations"] = []
        with self.assertRaisesRegex(ValueError, "two occurrences"):
            validate_interaction(one, self.ops)

    def test_reversed_before_offset_window_is_rejected(self):
        """OPC-D04: minOffset above maxOffset is refused even when the real edge distance is 1."""
        case = deepcopy(self.case)
        case["relations"][0].update(minOffset=2, maxOffset=1)
        with self.assertRaisesRegex(ValueError, "before offset"):
            validate_interaction(case, self.ops)

    def test_temporal_offsets_require_integers_not_boolean_or_float(self):
        for value in (True, 1.0, "1", None):
            case = deepcopy(self.case)
            case["relations"][0]["minOffset"] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "offset type"):
                validate_interaction(case, self.ops)

    def test_invalid_transaction_and_resource_labels_are_rejected(self):
        for field, value in (("transactionLabel", []), ("transactionRef", ""),
                             ("resourceLabels", "a"), ("resourceLabels", [[]]), ("resourceLabel", [])):
            case = deepcopy(self.case)
            case["occurrences"][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                validate_interaction(case, self.ops)

    def test_duplicate_expectation_ids_are_rejected(self):
        self.case['expectations'].append(dict(self.case['expectations'][0]))
        with self.assertRaises(ValueError):
            validate_interaction(self.case, self.ops)

    def test_reference_types_phase_and_case_domain_are_rejected(self):
        for field, value, message in [("operationId", ["WRITE"], "reference type"),
                                      ("phaseId", 1, "reference type"),
                                      ("stepRef", None, "reference type")]:
            case = deepcopy(self.case)
            case["occurrences"][0][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, message):
                validate_interaction(case, self.ops)
        case = deepcopy(self.case)
        case["relations"][0]["from"] = ["A"]
        with self.assertRaisesRegex(ValueError, "reference type"):
            validate_interaction(case, self.ops)
        case = deepcopy(self.case)
        case["domainRef"] = "OTHER"
        with self.assertRaisesRegex(ValueError, "case domain"):
            validate_interaction(case, self.ops)
        case["domainRef"] = "CLK"
        validate_interaction(case, self.ops)
        case["expectations"][0]["phase"] = "later"
        with self.assertRaisesRegex(ValueError, "expectation phase"):
            validate_interaction(case, self.ops)
        self.ops["READ"]["phases"][0]["samplingPhase"] = "later"
        with self.assertRaisesRegex(ValueError, "sampling phase"):
            validate_interaction(self.case, self.ops)
