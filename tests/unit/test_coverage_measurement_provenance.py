from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from functional_coverage import aggregate, observation, map_obligations


class MeasurementProvenanceTest(unittest.TestCase):
    def test_old_link_or_review_is_not_current_even_with_same_definition_digest(self):
        link = dict(id="L", obligationId="O", binRef="B", profileId="P", definitionDigest="D", snapshotId="S")
        review = dict(linkId="L", decision="approved", profileId="P", definitionDigest="D", snapshotId="S")
        measurement = dict(binRef="B", definitionDigest="D", instanceRef="I", runId="R",
                           status="measured", hitCount=1, snapshotId="S")
        for candidate, approval in ((dict(link, snapshotId="old"), review),
                                    (link, dict(review, snapshotId="old"))):
            row = map_obligations([candidate], [dict(id="B", kind="normal", atLeast=1)], [measurement],
                                  {"L": approval}, profile="P", definition_digest="D", snapshot_id="S")["O"]
            self.assertEqual(row["bins"][0]["linkState"], "stale")
            self.assertEqual(row["stimulusObserved"], "unknown")

    def test_non_evidence_measurement_spellings_never_count_as_hits(self):
        bin_def = dict(id="B", kind="normal", atLeast=1)
        for provenance in (" DEMO ", " Synthetic ", " NOT_RUN ", " not_implemented "):
            with self.subTest(provenance=provenance):
                measurement = dict(binRef="B", definitionDigest="D", instanceRef="I", runId="R",
                                   status="measured", hitCount=5, provenance=provenance)
                result = aggregate([bin_def], [measurement], definition_digest="D", instance_ref="I", profile="P")
                self.assertEqual(result["normal"]["knownCovered"], 0)
                self.assertIsNone(result["normal"]["simpleBinRate"])
                self.assertEqual(observation(bin_def, measurement), "unknown")
