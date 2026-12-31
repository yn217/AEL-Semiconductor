"""#326 / docs/42 §9.2 memory analysis rules; MEM-D01..D05 on provisional fixtures. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import memory_contract as mc
from memory_contract import address_relation, compare_views, expected_cycle, port_combinations

MEM = dict(depth=16, width=32, bankCount=4, addressMapping="low_interleave")
PORT = dict(writeMaskGranularity=8)
BIT_PORT = dict(writeMaskGranularity=1)


class MemoryContract(unittest.TestCase):
    def test_sparse_masks_do_not_allocate_or_scan_entire_word(self):
        memory = dict(width=10**12)
        self.assertEqual(mc.check_mask(memory, BIT_PORT, 1)["status"], "ok")
        self.assertEqual(mc.mask_bits(memory, BIT_PORT, 1), 1)
        self.assertEqual(mc.mask_bits(memory, BIT_PORT, 0), 0)

    def test_address_and_mask_checks(self):
        self.assertEqual(mc.check_address(MEM, 15)["status"], "in_range")
        self.assertEqual(mc.check_address(MEM, 16)["status"], "out_of_range")
        self.assertEqual(mc.check_address(MEM, -1)["status"], "out_of_range")
        self.assertEqual(mc.check_address(MEM, True)["status"], "unknown")
        self.assertEqual(mc.check_address({}, 0)["status"], "unknown")
        self.assertEqual(mc.check_mask(MEM, PORT, 0b1111)["status"], "ok")
        self.assertEqual(mc.check_mask(MEM, PORT, 0b10000)["status"], "out_of_range")
        self.assertEqual(mc.check_mask(MEM, dict(writeMaskGranularity=12), 1)["status"], "bad_granularity")
        self.assertEqual(mc.check_mask(MEM, {}, 1)["status"], "unknown")

    def test_bank_row_mapping(self):
        self.assertEqual(mc.bank_row(MEM, 6), dict(status="ok", bank=2, row=1))
        high = dict(MEM, addressMapping="high_partition")
        self.assertEqual(mc.bank_row(high, 6), dict(status="ok", bank=1, row=2))
        self.assertEqual(mc.bank_row(dict(MEM, bankCount=1), 6)["bank"], 0)
        self.assertEqual(mc.bank_row(dict(MEM, addressMapping=None), 6)["status"], "unknown")
        self.assertEqual(mc.bank_row(MEM, 99)["status"], "unknown")
        self.assertEqual(mc.bank_row(dict(MEM, bankCount=3), 1)["status"], "unknown")
        self.assertIn("DEPTH_NOT_DIVISIBLE_BY_BANKS", [f["code"] for f in mc.check_memory(dict(MEM, bankCount=3))])

    def test_unstated_bank_count_is_unknown_not_one(self):
        unstated = dict(depth=16, width=32, addressMapping="low_interleave", ports=[dict(id="a", kind="rw")])
        self.assertIn("BANK_COUNT_UNSTATED", [f["code"] for f in mc.check_memory(unstated)])
        self.assertEqual(mc.bank_row(unstated, 6)["status"], "unknown")
        self.assertEqual(mc.classify_pair(unstated, dict(address=1), dict(address=5))["addressRelation"], "unknown")
        self.assertEqual({c["addressRelation"] for c in port_combinations(unstated)}, {"same_address", "unknown"})
        self.assertEqual(mc.bank_row(dict(unstated, bankCount=1), 6)["bank"], 0)

    def test_pair_classification(self):
        c = lambda a, b: mc.classify_pair(MEM, a, b, BIT_PORT, BIT_PORT)
        self.assertEqual(c(dict(address=5, mask=3), dict(address=5, mask=6)),
                         dict(addressRelation="same_address", maskRelation="overlap"))
        self.assertEqual(c(dict(address=5, mask=1), dict(address=5, mask=2))["maskRelation"], "disjoint")
        self.assertEqual(c(dict(address=1), dict(address=5))["addressRelation"], "same_bank_diff_address")
        self.assertEqual(c(dict(address=1), dict(address=2))["addressRelation"], "diff_bank")
        self.assertEqual(c(dict(address=5), dict(address=5))["maskRelation"], "unknown")
        self.assertEqual(c(dict(address=5), dict(address=99))["addressRelation"], "unknown")

    def test_pair_mask_relation_follows_granularity_lanes(self):
        lanes = mc.classify_pair(MEM, dict(address=5, mask=1), dict(address=5, mask=1), PORT, PORT)
        self.assertEqual(lanes["maskRelation"], "overlap")
        self.assertEqual(mc.classify_pair(MEM, dict(address=5, mask=1), dict(address=5, mask=1))["maskRelation"], "unknown")

    def test_read_latency_points_are_distinct(self):
        t = mc.read_timing(10, 2, 13)
        self.assertEqual((t["acceptCycle"], t["presentCycle"], t["consumeCycle"], t["status"]), (10, 12, 13, "ok"))
        self.assertEqual(mc.read_timing(10, 2)["status"], "unknown")
        self.assertEqual(mc.read_timing(10, 2, 11)["status"], "consume_before_present")
        self.assertIsNone(mc.read_timing(None, 2)["presentCycle"])
        self.assertEqual(mc.read_timing(1, -1)["status"], "unknown")

    def test_d01_d03_read_response_and_update_are_separate(self):
        wr = dict(writeResult="written", sourceAnchors=A)
        old = mc.collide(dict(readResult="old", **wr), 0x12, 0x34, 0x99)
        self.assertEqual((old["read"]["value"], old["update"]["value"]), (0x12, 0x34))     # D01
        new = mc.collide(dict(readResult="new", **wr), 0x12, 0x34, 0x99)
        self.assertEqual(new["read"]["value"], 0x34)                                      # D02
        hold = mc.collide(dict(readResult="no_change", **wr), 0x12, 0x34, 0x99)
        self.assertEqual((hold["read"]["value"], hold["update"]["value"]), (0x99, 0x34))   # D03
        blocked = mc.collide(dict(readResult="old", writeResult="not_written", sourceAnchors=A), 0x12, 0x34, 0)
        self.assertEqual(blocked["update"]["value"], 0x12)
        und = mc.collide(dict(readResult="undefined", writeResult="undefined", sourceAnchors=A), 1, 2, 3)
        self.assertEqual((und["read"]["status"], und["update"]["status"]), ("undefined", "undefined"))
        unk = mc.collide(dict(readResult="unknown", sourceAnchors=A), 1, 2, 3)
        self.assertEqual((unk["read"]["status"], unk["update"]["status"]), ("unknown", "unknown"))
        with self.assertRaises(ValueError):
            mc.collide({}, 1, 2, 3)

    def test_unsourced_collision_rule_is_unknown_for_read_and_update(self):
        for rule in (dict(readResult="old", writeResult="written"), dict(readResult="old", writeResult="written", sourceAnchors=[])):
            out = mc.collide(rule, 0x12, 0x34, 0x99)
            self.assertEqual((out["read"]["status"], out["update"]["status"]), ("unknown", "unknown"))

    def test_d04_duplicate_write_priority(self):
        a, b = dict(address=5, mask=3), dict(address=5, mask=6)
        diag = lambda *args, **kw: mc.diagnose_write_write(MEM, *args, port_a=BIT_PORT, port_b=BIT_PORT, **kw)
        self.assertEqual(diag(a, b)["code"], "MISSING_WRITE_PRIORITY")
        self.assertEqual(diag(a, b, "port_b", anchors=A)["status"], "resolved")
        self.assertEqual(diag(a, b, "port_b")["code"], "PRIORITY_UNSOURCED")
        self.assertEqual(diag(a, dict(address=5, mask=4))["status"], "no_conflict")
        self.assertEqual(diag(a, dict(address=6, mask=3))["status"], "no_conflict")
        self.assertEqual(diag(dict(address=5), b)["status"], "unknown")
        self.assertEqual(mc.diagnose_write_write(MEM, a, b)["status"], "unknown")
        self.assertEqual(diag(a, b, "unknown")["code"], "MISSING_WRITE_PRIORITY")

    def test_d05_cross_domain(self):
        a, b = dict(domainRef="clkA"), dict(domainRef="clkB")
        self.assertEqual(mc.check_common_edge(a, b, True)["status"], "violation")
        self.assertEqual(mc.check_common_edge(a, b)["status"], "timing_undefined")
        self.assertEqual(mc.check_common_edge(a, a, True)["status"], "same_domain")
        self.assertEqual(mc.check_common_edge(a, {})["status"], "unknown")
        self.assertEqual(mc.check_common_edge(dict(domainRef='unknown'), dict(domainRef='unknown'), True)['status'], 'unknown')
        unknown_ports = [dict(id='R', kind='r', domainRef='unknown'),
                         dict(id='W', kind='w', domainRef='unknown', writeMaskGranularity=1)]
        self.assertEqual(expected_cycle(mem(ports=unknown_ports, collisionRules=[rule('new')]), {3: 0x12}, CYCLE)
                         ['reads']['R'][0], 'unknown')


A = ['A-1']


def mem(**kw):
    base = dict(depth=16, width=8, bankCount=1,
                ports=[dict(id='R', kind='r', domainRef='clk'), dict(id='W', kind='w', domainRef='clk', writeMaskGranularity=1)],
                collisionRules=[])
    base.update(kw)
    return base


def rule(result, **kw):
    base = dict(portPair=['R', 'W'], addressRelation='same_address', operationPair=['read', 'write'],
                timingRelation='same_cycle', maskRelation='not_applicable', readResult=result, sourceAnchors=A)
    return dict(base, **kw)


CYCLE = [dict(port='W', op='write', address=3, data=0x34, mask='full'), dict(port='R', op='read', address=3)]


class ExpectedTests(unittest.TestCase):
    def test_missing_mask_is_unknown_and_full_word_must_be_explicit(self):
        write = dict(port='W', op='write', address=3, data=0x34)
        self.assertEqual(expected_cycle(mem(), {3: 0x12}, [write])['post'][3][0], 'unknown')
        self.assertEqual(expected_cycle(mem(), {3: 0x12}, [dict(write, mask='full')])['post'][3], ('value', 0x34))

    def test_read_response_and_memory_write_policy_are_independent(self):
        m = mem(collisionRules=[rule('old', writeResult='not_written')])
        cycle = expected_cycle(m, {3: 0x12}, CYCLE)
        self.assertEqual(cycle['reads']['R'], ('value', 0x12))
        self.assertEqual(cycle['post'][3], ('value', 0x12))

    def test_write_result_undefined_and_unknown_are_reflected(self):
        for policy, expected in (('undefined', 'undefined'), ('unknown', 'unknown')):
            m = mem(collisionRules=[rule('old', writeResult=policy)])
            self.assertEqual(expected_cycle(m, {3: 0x12}, CYCLE)['post'][3][0], expected)

    def test_write_result_applies_only_to_a_read_write_collision(self):
        m = mem(collisionRules=[rule('old', writeResult='not_written')])
        self.assertEqual(expected_cycle(m, {3: 0x12}, CYCLE[:1])['post'][3], ('value', 0x34))

    def test_unrelated_domain_does_not_poison_same_domain_collision(self):
        m = mem(ports=[dict(id='R', kind='r', domainRef='A'), dict(id='W', kind='w', domainRef='A'),
                       dict(id='W2', kind='w', domainRef='B')], collisionRules=[rule('new')])
        cycle = CYCLE + [dict(port='W2', op='write', address=4, data=3)]
        self.assertEqual(expected_cycle(m, {3: 0x12}, cycle)['reads']['R'], ('value', 0x34))
        with self.assertRaises(ValueError):
            expected_cycle(m, {}, [dict(port='R', op='write', address=0, data=0)])

    def test_rule_for_different_operation_or_timing_is_not_applied(self):
        for extra in (dict(operationPair=['write', 'read']), dict(timingRelation='different_cycle')):
            m = mem(collisionRules=[rule('new', **extra)])
            self.assertEqual(expected_cycle(m, {3: 0x12}, CYCLE)['reads']['R'][0], 'unknown')

    def test_rule_without_stated_conditions_is_unknown_not_matched(self):
        for field in ('operationPair', 'timingRelation', 'maskRelation'):
            r = dict(rule('new'))
            del r[field]
            self.assertEqual(expected_cycle(mem(collisionRules=[r]), {3: 0x12}, CYCLE)['reads']['R'][0], 'unknown', field)

    def run_rule(self, result, **kw):
        return expected_cycle(mem(collisionRules=[rule(result)] if result else []), {3: 0x12}, CYCLE, **kw)

    def test_old_new_no_change_are_distinguished(self):
        self.assertEqual(self.run_rule('old')['reads']['R'], ('value', 0x12))
        self.assertEqual(self.run_rule('new')['reads']['R'], ('value', 0x34))
        self.assertEqual(self.run_rule('no_change', previous_output=0x99)['reads']['R'], ('value', 0x99))
        self.assertEqual(self.run_rule('no_change')['reads']['R'][0], 'unknown')
        self.assertEqual(self.run_rule('old')['post'][3][0], 'unknown')   # no writeResult stated: the update is not guessed
        written = mem(collisionRules=[rule('old', writeResult='written')])
        self.assertEqual(expected_cycle(written, {3: 0x12}, CYCLE)['post'][3], ('value', 0x34))

    def test_missing_or_unsourced_rule_is_unknown_not_guessed(self):
        out = self.run_rule(None)
        self.assertEqual(out['reads']['R'][0], 'unknown')
        self.assertEqual(out['notes'][0]['kind'], 'read_result_missing')
        unsourced = mem(collisionRules=[dict(rule('new'), sourceAnchors=[])])
        self.assertEqual(expected_cycle(unsourced, {3: 0x12}, CYCLE)['reads']['R'][0], 'unknown')
        self.assertEqual(self.run_rule('undefined')['reads']['R'][0], 'undefined')

    def test_unstated_read_result_shows_the_spec_anchor_as_evidence(self):
        out = expected_cycle(mem(sourceAnchors=A), {3: 0x12}, CYCLE)
        self.assertEqual(out['notes'][0]['anchors'], A)
        self.assertEqual(expected_cycle(mem(), {3: 0x12}, CYCLE)['notes'][0]['anchors'], [])

    def test_mask_is_lanes_of_write_mask_granularity(self):
        lanes = mem(ports=[dict(id='R', kind='r', domainRef='clk'), dict(id='W', kind='w', domainRef='clk', writeMaskGranularity=8)],
                    width=8)
        write = lambda mask: [dict(port='W', op='write', address=3, data=0x34, mask=mask)]
        self.assertEqual(expected_cycle(lanes, {3: 0x12}, write(1))['post'][3], ('value', 0x34))
        self.assertEqual(expected_cycle(lanes, {3: 0x12}, write(0))['post'][3], ('value', 0x12))
        with self.assertRaises(ValueError):
            expected_cycle(lanes, {3: 0x12}, write(2))

    def test_mask_without_granularity_is_unknown_and_bad_granularity_is_rejected(self):
        no_gran = mem(ports=[dict(id='R', kind='r', domainRef='clk'), dict(id='W', kind='w', domainRef='clk')], width=8)
        partial = [dict(port='W', op='write', address=3, data=0x34, mask=1)]
        self.assertEqual(expected_cycle(no_gran, {3: 0x12}, partial)['post'][3][0], 'unknown')
        bad = mem(ports=[dict(id='R', kind='r', domainRef='clk'), dict(id='W', kind='w', domainRef='clk', writeMaskGranularity=3)],
                  width=8)
        with self.assertRaises(ValueError):
            expected_cycle(bad, {3: 0x12}, partial)

    def test_mask_keeps_unmasked_bits_and_partial_write_needs_pre(self):
        w = [dict(port='W', op='write', address=1, data=0xFF, mask=0x0F)]
        self.assertEqual(expected_cycle(mem(), {1: 0xA0}, w)['post'][1], ('value', 0xAF))
        self.assertEqual(expected_cycle(mem(), {}, w)['post'][1][0], 'unknown')

    def test_overlapping_writes_need_a_sourced_priority(self):
        ports = [dict(id='W1', kind='w', domainRef='clk', writeMaskGranularity=1),
                 dict(id='W2', kind='w', domainRef='clk', writeMaskGranularity=1)]
        m = mem(ports=ports)
        acc = [dict(port='W1', op='write', address=2, data=0x11, mask='full'),
               dict(port='W2', op='write', address=2, data=0x22, mask='full')]
        out = expected_cycle(m, {2: 0}, acc)
        self.assertEqual(out['post'][2][0], 'unknown')
        self.assertEqual(out['notes'][0]['kind'], 'write_priority_missing')
        m['collisionRules'] = [dict(portPair=['W1', 'W2'], addressRelation='same_address', operationPair=['write', 'write'],
                                    timingRelation='same_cycle', maskRelation='overlap', priority='W2', sourceAnchors=A)]
        self.assertEqual(expected_cycle(m, {2: 0}, acc)['post'][2], ('value', 0x22))
        disjoint = [dict(acc[0], mask=0x0F), dict(acc[1], mask=0xF0)]
        self.assertEqual(expected_cycle(mem(ports=ports), {2: 0}, disjoint)['post'][2], ('value', 0x21))
        m['collisionRules'] = [dict(portPair=['W1', 'W2'], addressRelation='same_address', priority='unknown', sourceAnchors=A)]
        self.assertEqual(expected_cycle(m, {2: 0}, acc)['post'][2][0], 'unknown')

    def test_three_writers_judge_overlap_across_all_pairs(self):
        ports = [dict(id='W%d' % i, kind='w', domainRef='clk', writeMaskGranularity=1) for i in (1, 2, 3)]
        m = mem(ports=ports)
        acc = [dict(port='W%d' % i, op='write', address=2, data=d, mask=k)
               for i, d, k in ((1, 0x11, 1), (2, 0x22, 2), (3, 0x44, 4))]
        self.assertEqual(expected_cycle(m, {2: 0xF0}, acc)['post'][2], ('value', 0xF7))
        acc[2]['mask'] = 1
        out = expected_cycle(m, {2: 0xF0}, acc)
        self.assertEqual(out['post'][2][0], 'unknown')
        self.assertEqual(out['notes'][0]['kind'], 'write_priority_missing')

    def test_different_domains_collide_as_undefined(self):
        ports = [dict(id='R', kind='r', domainRef='a'), dict(id='W', kind='w', domainRef='b')]
        out = expected_cycle(mem(ports=ports, collisionRules=[rule('new')]), {3: 0x12}, CYCLE)
        self.assertEqual(out['reads']['R'][0], 'undefined')
        acc = [dict(CYCLE[0], domain='a'), dict(CYCLE[1], domain='b')]
        plain = [dict(id='R', kind='r'), dict(id='W', kind='w', writeMaskGranularity=1)]
        self.assertEqual(expected_cycle(mem(ports=plain, collisionRules=[rule('new')]), {3: 0x12}, acc)['reads']['R'][0], 'undefined')

    def test_missing_clock_domain_on_collision_is_unknown(self):
        plain = [dict(id='R', kind='r'), dict(id='W', kind='w', writeMaskGranularity=1)]
        out = expected_cycle(mem(ports=plain, collisionRules=[rule('new')]), {3: 0x12}, CYCLE)
        self.assertEqual(out['reads']['R'][0], 'unknown')
        self.assertEqual(out['post'][3][0], 'unknown')

    def test_several_writers_to_one_address_make_the_read_unknown_in_any_order(self):
        ports = [dict(id='R', kind='r', domainRef='clk'), dict(id='W1', kind='w', domainRef='clk', writeMaskGranularity=1),
                 dict(id='W2', kind='w', domainRef='clk', writeMaskGranularity=1)]
        m = mem(ports=ports, collisionRules=[dict(portPair=['R', 'W1'], addressRelation='same_address', readResult='old', sourceAnchors=A),
                                             dict(portPair=['R', 'W2'], addressRelation='same_address', readResult='new', sourceAnchors=A)])
        acc = [dict(port='W1', op='write', address=3, data=0x12), dict(port='W2', op='write', address=3, data=0x34),
               dict(port='R', op='read', address=3)]
        for order in (acc, list(reversed(acc))):
            out = expected_cycle(m, {3: 0}, order)
            self.assertEqual(out['reads']['R'][0], 'unknown')
            self.assertEqual(out['notes'][-1]['kind'], 'read_result_multiple_writers')

    def test_rule_bound_to_other_profile_or_snapshot_is_not_applied(self):
        for extra in (dict(profiles=['OTHER']), dict(snapshotId='OLD')):
            m = mem(collisionRules=[rule('new', **extra)])
            self.assertEqual(expected_cycle(m, {3: 0x12}, CYCLE, snapshot='NEW', profile='P')['reads']['R'][0], 'unknown')
        bound = mem(collisionRules=[rule('new', profiles=['P'], snapshotId='NEW')])
        self.assertEqual(expected_cycle(bound, {3: 0x12}, CYCLE, snapshot='NEW', profile='P')['reads']['R'], ('value', 0x34))
        self.assertEqual(expected_cycle(bound, {3: 0x12}, CYCLE)['reads']['R'][0], 'unknown')
        payload = mc.comparison_payload(mem(collisionRules=[rule('new', profiles=['OTHER'])]), {3: 0x12}, CYCLE, {}, 'NEW', 'P')
        self.assertEqual(payload['reads'][0]['state'], 'unknown')

    def test_mask_relation_rule_is_not_applied_to_read_write(self):
        m = mem(collisionRules=[rule('new', maskRelation='disjoint')])
        self.assertEqual(expected_cycle(m, {3: 0x12}, CYCLE)['reads']['R'][0], 'unknown')

    def test_cross_domain_read_write_makes_memory_undefined(self):
        ports = [dict(id='R', kind='r', domainRef='a'), dict(id='W', kind='w', domainRef='b', writeMaskGranularity=1)]
        out = expected_cycle(mem(ports=ports, collisionRules=[rule('new', writeResult='written')]), {3: 0x12}, CYCLE)
        self.assertEqual(out['reads']['R'][0], 'undefined')
        self.assertEqual(out['post'][3][0], 'undefined')

    def test_invalid_input_is_rejected(self):
        for bad in (dict(port='X', op='read', address=0), dict(port='R', op='read', address=16),
                    dict(port='W', op='write', address=0, data=256)):
            with self.assertRaises(ValueError):
                expected_cycle(mem(), {}, [bad])
        with self.assertRaises(ValueError):
            expected_cycle(mem(depth=0), {}, [])
        with self.assertRaises(ValueError):
            expected_cycle(mem(bankCount=3), {}, [])


class CombinationTests(unittest.TestCase):
    def test_bank_relation_needs_a_stated_mapping(self):
        banked = mem(bankCount=4)
        self.assertEqual(address_relation(banked, 1, 5), 'unknown')
        self.assertEqual(address_relation(dict(banked, addressMapping='low_bits'), 1, 5), 'different_address_same_bank')
        self.assertEqual(address_relation(dict(banked, addressMapping='high_bits'), 1, 5), 'different_bank')
        self.assertEqual(address_relation(banked, 2, 2), 'same_address')
        with self.assertRaises(ValueError):
            address_relation(banked, 0, 16)

    def test_port_combinations(self):
        single = {(c['portPair'][0], c['portPair'][1], c['addressRelation']) for c in port_combinations(mem())}
        self.assertEqual(single, {('R', 'W', 'same_address'), ('R', 'W', 'different_address_same_bank')})
        self.assertEqual({c['addressRelation'] for c in port_combinations(mem(bankCount=2))}, {'same_address', 'unknown'})
        rw = mem(ports=[dict(id='P', kind='rw')])
        self.assertEqual(port_combinations(rw)[0]['portPair'], ['P', 'P'])


class CompareTests(unittest.TestCase):
    def test_sequence_does_not_promote_observations_to_expected_state(self):
        cycles = [dict(cycle=0, accesses=CYCLE, observations={"rtl": dict(snapshot="S", profile="P", post={3: 99})}),
                  dict(cycle=1, accesses=[dict(port="R", op="read", address=3)]),
                  dict(cycle=2, accesses=[dict(port="W", op="write", address=3, data=7, mask='full')]),
                  dict(cycle=3, accesses=[dict(port="R", op="read", address=3)])]
        result = list(mc.evaluate_memory_sequence(mem(), {3: 0x12}, cycles, snapshot="S", profile="P"))
        self.assertEqual(result[0]["prediction"]["post"][3][0], "unknown")
        self.assertEqual(result[1]["prediction"]["reads"]["R"][0], "unknown")
        self.assertEqual(result[3]["prediction"]["reads"]["R"], ("value", 7))
        with self.assertRaises(ValueError):
            list(mc.evaluate_memory_sequence(mem(), {}, [dict(cycle=1, accesses=[])], snapshot="S", profile="P"))

    def test_touched_sequence_preserves_unvisited_words(self):
        cycles = [dict(cycle=0, accesses=[dict(port='W', op='write', address=3, data=7, mask='full')]),
                  dict(cycle=1, accesses=[dict(port='R', op='read', address=4)],
                       observations={'rtl': dict(snapshot='S', profile='P', post={'3': 7})}),
                  dict(cycle=2, accesses=[dict(port='R', op='read', address=3)])]
        result = list(mc.evaluate_memory_sequence(mem(), {3: 1, 4: 2}, cycles,
                                                   snapshot='S', profile='P', touched_only=True))
        self.assertEqual(set(result[0]['prediction']['post']), {3})
        self.assertEqual(next(r['status'] for r in result[1]['comparison']['rows'] if r['key'] == 3), 'match')
        self.assertEqual(result[2]['prediction']['reads']['R'], ('value', 7))

    def test_non_integer_and_out_of_width_samples_do_not_match(self):
        cycle = expected_cycle(mem(), {3: 1}, [])
        for value in (True, 1.0, '1', -1, 1 << mem()['width']):
            rows = compare_views(mem(), cycle, {'rtl': dict(post={'3': value})})['rows']
            self.assertEqual(rows[0]['status'], 'invalid_observation')

    def test_json_address_keys_compare_and_conflicts_are_rejected(self):
        cycle = expected_cycle(mem(), {3: 0x12}, [])
        rows = compare_views(mem(), cycle, {'rtl': dict(snapshot='S', profile='P', post={'3': 0x12})}, 'S', 'P')['rows']
        self.assertEqual(rows[0]['status'], 'match')
        with self.assertRaises(ValueError):
            compare_views(mem(), cycle, {'rtl': dict(post={3: 1, '3': 2})})

    def test_spec_macro_rtl_rows_and_staleness(self):
        cycle = expected_cycle(mem(collisionRules=[rule('old')]), {3: 0x12}, CYCLE)
        obs = dict(macro=dict(snapshot='S1', profile='P', reads={'R': 0x12}, post={3: 0x34}),
                   rtl=dict(snapshot='S1', profile='P', reads={'R': 0x34}),
                   old=dict(snapshot='S0', profile='P', reads={'R': 0x12}))
        rows = {(r['source'], r['kind'], r['key']): r['status'] for r in compare_views(mem(), cycle, obs, 'S1', 'P')['rows']}
        self.assertEqual(rows[('macro', 'read', 'R')], 'match')
        self.assertEqual(rows[('rtl', 'read', 'R')], 'mismatch')
        self.assertEqual(rows[('rtl', 'memory', 3)], 'not_observed')
        self.assertEqual(rows[('old', 'read', 'R')], 'stale')

    def test_unknown_expectation_is_never_a_match(self):
        cycle = expected_cycle(mem(), {3: 0x12}, CYCLE)
        rows = compare_views(mem(), cycle, dict(rtl=dict(reads={'R': 0x12})))['rows']
        self.assertEqual([r['status'] for r in rows if r['kind'] == 'read'], ['unknown'])


class ReadCheckAndEvidenceTests(unittest.TestCase):
    def test_read_result_values_and_invalid_policy(self):
        self.assertEqual(mc.read_result("old", 1, 2, 3), 1)
        self.assertEqual(mc.read_result("new", 1, 2, 3), 2)
        self.assertEqual(mc.read_result("no_change", 1, 2, 3), 3)
        self.assertIsNone(mc.read_result("undefined", 1, 2, 3))
        with self.assertRaises(ValueError):
            mc.read_result("bogus", 1, 2, 3)

    def test_check_read_pass_fail_unknown(self):
        self.assertEqual(mc.check_read("new", 1, 2, 3, 2)["result"], "pass")
        bad = mc.check_read("new", 1, 2, 3, 1)
        self.assertEqual((bad["result"], bad["evidence"]["expected"]), ("fail", 2))
        self.assertEqual(mc.check_read("undefined", 1, 2, 3, 2)["result"], "unknown")
        self.assertEqual(mc.check_read("no_change", 1, 2, None, 2)["result"], "unknown")
        self.assertEqual(mc.check_read("old", 0, 2, 3, 0)["result"], "pass")

    def test_evidence_state(self):
        run = dict(profile="P1", snapshot="S1")
        self.assertEqual(mc.evidence_state(run, "P1", "S1"), "current")
        self.assertEqual(mc.evidence_state(run, "P2", "S1"), "stale")
        self.assertEqual(mc.evidence_state(run, "P1", "S2"), "stale")
        self.assertEqual(mc.evidence_state(dict(profile="P1"), "P1", "S1"), "unknown")


if __name__ == "__main__":
    unittest.main()
