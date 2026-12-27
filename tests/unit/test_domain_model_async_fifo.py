"""REM-040: domain_model rules applied to the real examples/async_fifo RTL/spec (structure extracted from the source, not hardcoded)."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import domain_model as dm

RTL = (ROOT / 'examples/async_fifo/rtl/async_fifo.sv').read_text(encoding='utf-8')
SPEC = (ROOT / 'examples/async_fifo/specs/async_fifo.md').read_text(encoding='utf-8')
CLOCKS = {'wclk': {}, 'rclk': {}}
RELATIONS = [dict(id='REL-AF', a='wclk', b='rclk', relation='asynchronous')]


def sync_chains(rtl):
    """Structural extraction: per always_ff clock, the [wr]qN_<name> registers assigned there -> (clock, name, stages)."""
    chains = {}
    for block in rtl.split('always_ff')[1:]:
        clock = re.match(r'\s*@\(\s*posedge\s+(\w+)', block).group(1)
        for stage, name in re.findall(r'[wr]q(\d+)_(\w+)\s*<=', block):
            chains.setdefault((clock, name), set()).add(int(stage))
    return {k: len(v) for k, v in chains.items()}


def crossings(rtl, specified):
    out = []
    for (clock, name), stages in sorted(sync_chains(rtl).items()):
        src = 'rclk' if clock == 'wclk' else 'wclk'
        out.append(dict(id='CX-' + name, anchorRef='async_fifo.sv:' + name, sourceClock=src, destClock=clock,
                        transfer='gray', syncStages=stages, specifiedStages=specified))
    return out


class AsyncFifo(unittest.TestCase):
    def test_spec_states_two_stage_gray_pointer_sync(self):
        self.assertIn('2段同期', SPEC)

    def test_extracted_structure_matches_the_two_stage_spec(self):
        cs = crossings(RTL, 2)
        self.assertEqual({c['id'] for c in cs}, {'CX-rgray', 'CX-wgray'})
        for c in cs:
            self.assertEqual(c['syncStages'], 2)
            self.assertEqual(dm.check_crossing(c, CLOCKS, RELATIONS), [])

    def test_removing_a_stage_in_the_source_is_reported_as_stage_mismatch(self):
        mutated = RTL.replace('wq2_rgray <= wq1_rgray;', '').replace('wq2_rgray <= \'0;', '')
        cs = {c['id']: c for c in crossings(mutated, 2)}
        self.assertEqual(cs['CX-rgray']['syncStages'], 1)
        self.assertEqual([f['code'] for f in dm.check_crossing(cs['CX-rgray'], CLOCKS, RELATIONS)], ['STAGE_MISMATCH'])

    def test_without_a_declared_relation_the_pair_stays_unknown(self):
        c = crossings(RTL, 2)[0]
        self.assertIn('RELATION_UNKNOWN', [f['code'] for f in dm.check_crossing(c, CLOCKS, [])])

    def test_reset_release_is_pending_while_the_destination_clock_is_stopped(self):
        reset = dict(id='RST-W', polarity='active_low', syncStages=2)
        self.assertEqual(dm.check_reset_release(reset, CLOCKS, destination_clock_running=False)[0]['code'],
                         'RELEASE_PENDING_CLOCK_STOPPED')
        self.assertEqual(dm.check_reset_release(reset, CLOCKS, destination_clock_running=True)[0]['code'], 'RELEASE_AFTER_EDGES')

    def test_matrix_has_both_directions_and_no_common_cycle(self):
        m = dm.build_matrix(CLOCKS, RELATIONS, crossings(RTL, 2))
        self.assertEqual({(c['source'], c['dest']) for c in m['cells']}, {('rclk', 'wclk'), ('wclk', 'rclk')})
        self.assertIs(m['commonCycle'], False)

    def test_report_import_is_not_analysis_success(self):
        s = dm.import_status(True, None, [dict(ruleId='CDC-1')])
        self.assertIsNone(s['analysisSucceeded'])
        self.assertEqual(s['safetyClaim'], 'none')


if __name__ == '__main__':
    unittest.main()
