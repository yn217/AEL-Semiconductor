"""Pre-adoption EXT-104 controls. No product policy or review state is changed."""
from hashlib import sha256
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from spec_rtl_fixture import compare_fixture as compare_acceptance

SPEC = ROOT / 'examples/sync_fifo/specs/fifo.md'
RTL = ROOT / 'examples/sync_fifo/rtl/sync_fifo.sv'
SPEC_DIGEST = 'b2c40eb4a34abc018b85d15185d138b25170c365ab34c692c28461d1dcfbcdb5'
RTL_DIGEST = '859d1519a15fb0bc6484c89218ed52308771289b85a078ff02a464bb8e7b55be'
AC = dict(id='EXT104-REQ-FIFO-007', condition='rst_n && rd_en && empty', expected='rd_accept=0',
          timing='sample[clk]')
WIDTHS = dict(rst_n=1, rd_en=1, empty=1, rd_accept=1, rd_valid=1)


class FixedFifoCandidateTest(unittest.TestCase):
    def test_fixed_input_versions(self):
        for path, digest in ((SPEC, SPEC_DIGEST), (RTL, RTL_DIGEST)):
            self.assertEqual(sha256(path.read_text(encoding='utf8').encode()).hexdigest(), digest, str(path))
        self.assertIn('REQ-FIFO-007', SPEC.read_text(encoding='utf8'))

    def test_four_status_controls(self):
        rtl = RTL.read_text(encoding='utf8')
        old = 'assign rd_accept = rst_n && rd_en && !empty;'
        self.assertEqual(rtl.count(old), 1)
        mutant = rtl.replace(old, 'assign rd_accept = rst_n && rd_en;')
        cases = (
            ('match', AC, rtl, {}, 'scoped_match'),
            ('missing empty gate', AC, mutant, {}, 'diff_candidate'),
            ('unapproved mapping', dict(AC, expected='read_ok=0'), rtl,
             {'read_ok': dict(rtl='rd_accept', approved=False)}, 'unknown'),
            ('registered response', dict(AC, expected='rd_valid=1'), rtl, {}, 'not_applicable'),
        )
        for name, acceptance, source, mapping, status in cases:
            with self.subTest(name):
                result = compare_acceptance(acceptance, source, mapping, WIDTHS)
                self.assertEqual(result['status'], status, result)
                self.assertIn('not full SV equivalence', result['limitations'])
                if status == 'diff_candidate':
                    self.assertEqual(result['twoState']['inputs'], dict(empty=1, rd_en=1, rst_n=1))
                if status == 'scoped_match':
                    self.assertEqual(result['fourState']['status'], 'consistent_when_guard_true')
