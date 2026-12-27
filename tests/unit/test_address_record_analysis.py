import unittest

from test_address_space_model import space, region, access, translation
from sael.core.address_record_analysis import analyze_address_records

SCOPE = dict(baseSnapshotId="SNAP-1", profileId="default", sourceAnchorRefs=["ANC-ADDR"])


def analyze(records, access_ids=("ACC-1",), **kw):
    args = dict(snapshot="SNAP-1", profile="default", instance_path=["top"], anchor_ids={"ANC-ADDR"},
                references={"targetRef": [dict(SCOPE, id="TGT-A")]})
    args.update(kw)
    return analyze_address_records(records, "SPACE-A", access_ids, **args)


class AddressRecordAnalysisTest(unittest.TestCase):
    def test_full_access_and_separate_error_responses(self):
        records = [space(["REG-1", "REG-2"]),
                   region("REG-1", "0", "16", decodeCondition="always", priority=1),
                   region("REG-2", "16", "16", decodeCondition="always", priority=1),
                   access(address="15", lengthBytes="2")]
        result = analyze(records, error_spec=dict(SCOPE, rules={"crossing": dict(response="SLVERR")}))
        self.assertEqual(result["analysis"]["overlaps"], [])
        event = result["accesses"][0]["events"][0]
        self.assertEqual((event["kind"], event["response"], event["sideEffect"]), ("crossing", "SLVERR", "unknown"))

    def test_unknown_decode_and_stale_context_do_not_invent_hit(self):
        records = [space(["REG-1"]), region("REG-1", "0", "16"), access(address="1")]
        self.assertEqual(analyze(records)["accesses"][0]["result"], "unknown")
        records[0]["baseSnapshotId"] = "OLD"
        self.assertEqual(analyze(records)["status"], "unknown")

    def test_word_width_requires_current_source(self):
        records = [space(["REG-1"], unit="word"),
                   region("REG-1", "0", "16", decodeCondition="always", priority=1), access(address="1")]
        self.assertEqual(analyze(records)["status"], "unknown")
        self.assertEqual(analyze(records, word_width=dict(SCOPE, bytes=4))["accesses"][0]["result"], "hit")
        self.assertEqual(analyze(records, word_width=dict(SCOPE, bytes=4, profileId="other"))["status"], "unknown")

    def test_alias_without_mapping_does_not_choose_a_winner(self):
        records = [space(["REG-1", "REG-2"]),
                   region("REG-1", "0", "16", decodeCondition="always", priority=1),
                   region("REG-2", "0", "16", decodeCondition="always", priority=2,
                          aliasRef="REG-1", translationRef="TR-1"), translation(), access(address="1")]
        result = analyze(records)
        self.assertEqual(result["analysis"]["overlaps"][0]["decodeWinner"], "unknown")
        self.assertEqual(result["accesses"][0]["result"], "unknown")
        records[3]["translationKind"] = "offset"
        result = analyze(records)
        self.assertEqual(result["analysis"]["overlaps"][0]["decodeWinner"], "REG-2")


if __name__ == "__main__":
    unittest.main()
