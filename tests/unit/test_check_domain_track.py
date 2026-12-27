import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import check_domain_track  # noqa: E402


def row(prefix, stage, depends=()):
    return {"prefix": prefix, "stage": f"後続拡張案(M2以降の候補)。依存順 {stage}/18", "dependsOn": list(depends)}


class CheckStageOrderTest(unittest.TestCase):
    def test_dependency_chain_in_order_passes(self):
        rows = [row("CFG", 1), row("IF", 2, ["CFG"]), row("CSR", 3, ["CFG", "IF"])]
        self.assertEqual(check_domain_track.check_stage_order(rows), [])

    def test_dependency_placed_after_dependent_is_reported(self):
        rows = [row("CSR", 1, ["CFG"]), row("CFG", 2)]
        errors = check_domain_track.check_stage_order(rows)
        self.assertEqual(len(errors), 1)
        self.assertIn("CSR: stage 1 is not after dependency CFG (2)", errors[0])

    def test_duplicate_stage_number_is_reported(self):
        rows = [row("CFG", 1), row("IF", 1, ["CFG"])]
        errors = check_domain_track.check_stage_order(rows)
        self.assertIn("stage numbers must be unique and run 1..N", errors)

    def test_missing_stage_number_is_reported(self):
        rows = [{"prefix": "CFG", "stage": "後続拡張案", "dependsOn": []}]
        self.assertEqual(check_domain_track.check_stage_order(rows),
                         ["CFG: stage number missing", "stage numbers must be unique and run 1..N"])

    def test_missing_result_test_file_is_reported(self):
        row_data = {"evidence": {"results": [{"command": "PYTHONPATH=. python tests/unit/test_absent_xyz.py"}]}}
        errors = check_domain_track.check_result_commands("CSR", row_data)
        self.assertEqual(errors, ["CSR: result test file not found tests/unit/test_absent_xyz.py"])

    def test_existing_result_test_file_passes(self):
        row_data = {"evidence": {"results": [{"command": "PYTHONPATH=. python tests/unit/test_csr_model.py"}]}}
        self.assertEqual(check_domain_track.check_result_commands("CSR", row_data), [])

    def test_basis_pointing_to_acceptance_section_passes(self):
        counterexample = {"id": "DFT-D01", "basis": "docs/49-dft-contract.md 9.5 受入ケース DFT-D01(tests/x.json)"}
        self.assertEqual(check_domain_track.check_basis("DFT", counterexample, "49-dft-contract.md"), [])

    def test_basis_pointing_to_open_issues_chapter_is_reported(self):
        counterexample = {"id": "DFT-D01", "basis": "docs/49-dft-contract.md 8 受入ケース DFT-D01(tests/x.json)"}
        errors = check_domain_track.check_basis("DFT", counterexample, "49-dft-contract.md")
        self.assertEqual(errors, ["DFT: DFT-D01 basis section 8 not found in 49-dft-contract.md"])

    def test_basis_for_other_document_is_reported(self):
        counterexample = {"id": "DFT-D01", "basis": "docs/50-address-space-contract.md 9.5 受入ケース DFT-D01(x)"}
        errors = check_domain_track.check_basis("DFT", counterexample, "49-dft-contract.md")
        self.assertEqual(errors, ["DFT: DFT-D01 basis points to 50-address-space-contract.md, expected 49-dft-contract.md"])

    def test_committed_map_passes_full_check(self):
        self.assertEqual(check_domain_track.check(), [])


if __name__ == "__main__":
    unittest.main()
