import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from sael.verification.ip_oracle_runner import run_pinned_oracle, source_digest, VERSION
from sael.verification.verification_pattern_detail import pattern_verdict


class PinnedOracleTest(unittest.TestCase):
    def test_pins_and_checkpoint_completeness(self):
        reset = dict(reset=True, wr_req=False, rd_req=False, wr_data=0,
                     observed=dict(wptr=0, rptr=0, rd_valid=0, rd_data=0))
        request = dict(fixtureId="sync_fifo", profileId="default", snapshotId="S1",
                       sourceDigest=source_digest("sync_fifo"), oracleVersion=VERSION,
                       initialState=dict(kind="reset"), requiredCheckpointIds=["wptr", "rptr"],
                       events=[dict(domain="clk", edge=0, phase="post", native=reset)])
        evaluate = lambda r: run_pinned_oracle(r, snapshot_id="S1", profile_id="default")
        self.assertEqual(evaluate(request)["status"], "pass")
        self.assertEqual(evaluate(dict(request, snapshotId="S0"))["status"], "unknown")
        result = evaluate(dict(request, requiredCheckpointIds=["wptr", "memory"]))
        self.assertEqual((result["status"], result["missingCheckpoints"]), ("unknown", ["memory"]))
        self.assertEqual(evaluate(dict(request, events=[dict(native=reset)]))["status"], "unknown")
        self.assertEqual(evaluate(dict(request, events=[dict(domain="clk", edge=0, phase="pre", native=reset)]))["status"], "unknown")
        event = request["events"][0]
        self.assertEqual(evaluate(dict(request, events=[event, event]))["status"], "unknown")

    def test_source_links_discarded_for_mismatched_versions(self):
        cp = dict(id="CP", required=True, result="pass", freshness="current",
                  sourceAnchorRefs=["A1"], snapshotId="S0")
        self.assertEqual(pattern_verdict("P", "S1", [cp])["checkpoints"][0]["sourceAnchorRefs"], [])
        cp["snapshotId"] = "S1"
        self.assertEqual(pattern_verdict("P", "S1", [cp])["checkpoints"][0]["sourceAnchorRefs"], ["A1"])


if __name__ == "__main__":
    unittest.main()
