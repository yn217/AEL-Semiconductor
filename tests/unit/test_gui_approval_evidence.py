import hashlib
import tempfile
import unittest
from pathlib import Path
from sael.core.gui_acceptance_gate import verified_obligation_approvals


class ApprovalEvidenceTests(unittest.TestCase):
    def test_not_applicable_requires_current_review_evidence(self):
        baseline = dict(commitSha='C', specRevision='S', fixtureDigest='F')
        with tempfile.TemporaryDirectory() as directory:
            data = b'human reviewed applicability'
            Path(directory, 'review.txt').write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            approval = dict(**baseline, obligationId='O', provenance='human_approval',
                            reviewerType='human', reviewerId='reviewer', result='approved',
                            notApplicable=True, reason='outside scope', evidenceDigest=digest,
                            reviewEvidence=dict(path='review.txt', digest=digest))
            self.assertEqual(verified_obligation_approvals([approval], baseline, directory), [approval])
            self.assertEqual(verified_obligation_approvals([approval], baseline, None), [])
            self.assertEqual(verified_obligation_approvals([dict(approval, commitSha='old')], baseline, directory), [])
            Path(directory, 'review.txt').write_bytes(b'changed')
            self.assertEqual(verified_obligation_approvals([approval], baseline, directory), [])


if __name__ == '__main__':
    unittest.main()
