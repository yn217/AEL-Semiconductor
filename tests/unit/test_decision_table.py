import json
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from decision_table import DecisionTablePreview, case_id, gap_kind, verification_state


def literal(n):
    return dict(kind="literal", value=dict(type="integer", value=str(n)), sourceAnchorRefs=["ANC-SPEC"])


def fifo_table():
    axes = [("rst", ["0", "1"]), ("occ", ["empty", "full", "middle"]),
            ("wr", ["0", "1"]), ("rd", ["0", "1"])]
    rules = []
    for reset, occ, wr, rd in product(*(values for _, values in axes)):
        wa = int(reset == "1" and wr == "1" and occ != "full")
        ra = int(reset == "1" and rd == "1" and occ != "empty")
        pre = {"empty": 0, "middle": 4, "full": 8}[occ]
        post = pre + wa - ra if reset == "1" else 0
        selection = dict(rst=reset, occ=occ, wr=wr, rd=rd)
        values = dict(wr_accept=wa, rd_accept=ra, post_occupancy=post, post_rd_valid=ra)
        rules.append(dict(id="R-" + str(len(rules)), selector={k: [v] for k, v in selection.items()},
                          expectations={k: literal(v) for k, v in values.items()},
                          priority=None, priorityAnchorRefs=[]))
    return dict(id="DT-FIFO", profileId="default", axes=[
        dict(id=k, partitions=[dict(id=v) for v in values]) for k, values in axes],
        outputs=[dict(id=k) for k in ("wr_accept", "rd_accept", "post_occupancy", "post_rd_valid")],
        rules=rules)


class DecisionTableTest(unittest.TestCase):
    def test_overridden_rule_links_do_not_verify_winning_expectation(self):
        table = fifo_table()
        table['rules'] = [dict(id=rule, selector={}, expectations={'wr_accept': literal(value)},
                               priority=priority, priorityAnchorRefs=['P'])
                          for rule, value, priority in [('LOW', 0, 1), ('HIGH', 1, 2)]]
        preview = DecisionTablePreview(table, verified_rule_ids=['LOW', 'HIGH'], output_links={
            ('LOW', 'wr_accept'): dict(obligationRefs=['LOW-OB'], traceRefs=['LOW-TR']),
            ('HIGH', 'wr_accept'): dict(obligationRefs=['HIGH-OB'], traceRefs=['HIGH-TR'])})
        cell = preview.page(0, 1)['rows'][0]['cells'][0]
        self.assertEqual(cell['obligationRefs'], ['HIGH-OB'])
        self.assertEqual(cell['traceRefs'], ['HIGH-TR'])

    def test_identity_index_does_not_evaluate_rules(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        import sael.combination.combination_read_api as read_api
        preview = DecisionTablePreview(fifo_table())
        expected = {row['id']: i for i, row in enumerate(preview.page(0, 100)['rows'])}
        view = SimpleNamespace()
        with patch.object(preview, '_row', side_effect=AssertionError('unexpected evaluation')):
            self.assertEqual(read_api._case_ordinals(view, preview, preview.table, 'digest'), expected)
        for ordinal in (-1, preview.total, True):
            with self.assertRaises(ValueError):
                preview.case_identity_at(ordinal)

    def test_concurrent_identity_index_requests_share_one_build(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from types import SimpleNamespace
        from unittest.mock import patch
        import sael.combination.combination_read_api as read_api
        preview = DecisionTablePreview(fifo_table())
        view, start = SimpleNamespace(), Barrier(4)
        def request(_):
            start.wait(timeout=5)
            return read_api._case_ordinals(view, preview, preview.table, 'digest')
        with patch.object(preview, 'case_identity_at', wraps=preview.case_identity_at) as identity:
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(request, range(4)))
        self.assertTrue(all(result is results[0] for result in results))
        self.assertEqual(identity.call_count, preview.total)

    def test_fixed_conditions_preserve_full_denominator(self):
        preview = DecisionTablePreview(fifo_table())
        for gaps in (False, True):
            page = preview.page(size=5, filters={"rst": "1", "occ": "full"}, gaps_only=gaps)
            self.assertEqual((page["totalAll"], page["total"]), ("24", "4"))
        self.assertEqual(preview.page(size=1)["totalAll"], "24")

    def test_search_scans_bounded_pages_and_combines_with_filters(self):
        table = dict(id="DT-SEARCH", profileId="default",
                     axes=[dict(id="axis", partitions=[dict(id=f"v{i:04}") for i in range(1100)])],
                     outputs=[dict(id="out")],
                     rules=[dict(id="SPECIAL", selector={"axis": ["v1099"]},
                                 expectations={"out": literal(1)}, priority=None, priorityAnchorRefs=[])])
        preview = DecisionTablePreview(table, verified_rule_ids=["SPECIAL"])
        first = preview.page(size=5, search="special")
        self.assertEqual((first["rows"], first["scanned"], first["next"]), ([], 1000, "1000"))
        last = preview.page(start=int(first["next"]), size=5, search="special")
        self.assertEqual([r["selections"]["axis"] for r in last["rows"]], ["v1099"])
        self.assertIsNone(last["next"])
        filtered = preview.page(size=5, filters={"axis": "v1099"}, search="SPECIAL", gaps_only=True)
        self.assertEqual(filtered["rows"], [])
        self.assertEqual(preview.page(size=5, search="V1099")["rows"], [])
        with self.assertRaises(ValueError):
            preview.page(search="x" * 129)

    def test_search_does_not_build_cells_for_rejected_rows(self):
        from unittest.mock import patch
        preview = DecisionTablePreview(fifo_table())
        all_rows = preview.page(size=100)["rows"]
        for query in ("empty", "wr_accept", "rst", all_rows[-1]["id"], "not-present"):
            expected = [row for row in all_rows if any(query.casefold() in label.casefold() for label in (
                row["id"], *row["selections"].keys(), *row["selections"].values(),
                *(cell["outputId"] for cell in row["cells"]),
                *(rule for cell in row["cells"] for rule in cell["matchedRuleIds"])))]
            with patch.object(preview, "_row", wraps=preview._row) as build_row:
                result = preview.page(size=100, search=query)
                self.assertEqual(result["rows"], expected)
                self.assertEqual(build_row.call_count, len(expected))
            gaps = [row for row in expected if any(
                cell["specificationState"] != "defined" for cell in row["cells"])]
            self.assertEqual(preview.page(size=100, search=query, gaps_only=True)["rows"], gaps)

    def test_gap_filter_resumes_at_raw_ordinal_without_skipping(self):
        table = dict(id="DT-GAP", profileId="default",
                     axes=[dict(id="x", partitions=[dict(id=str(i).zfill(4)) for i in range(1102)])],
                     outputs=[dict(id="out")],
                     rules=[dict(id="R", selector={"x": [str(i).zfill(4) for i in range(1000)]},
                                 expectations={"out": literal(1)}, priority=None, priorityAnchorRefs=[])])
        preview = DecisionTablePreview(table, verified_rule_ids=["R"])
        first = preview.page(0, 2, gaps_only=True)
        self.assertEqual(first["rows"], [])
        self.assertEqual(first["next"], "1000")
        second = preview.page(int(first["next"]), 2, gaps_only=True)
        self.assertEqual([r["selections"]["x"] for r in second["rows"]], ["1000", "1001"])
        self.assertEqual(second["next"], "1002")
        self.assertEqual(preview.page(0, 2, {"x": "1001"}, True)["rows"][0]["selections"], {"x": "1001"})
        self.assertIsNone(preview.page(1101, 2, gaps_only=True)["next"])
        with self.assertRaises(ValueError):
            preview.page(0, 2, gaps_only="true")

    def test_indexed_rules_match_full_scan_in_source_order(self):
        table = fifo_table()
        table["rules"].extend([
            dict(id="R-ALL", selector={}, expectations={"wr_accept": literal(0)},
                 priority=None, priorityAnchorRefs=[]),
            dict(id="R-PART", selector={"occ": ["full", "empty"], "wr": ["1"]},
                 expectations={"rd_accept": literal(1)}, priority=None, priorityAnchorRefs=[]),
        ])
        preview = DecisionTablePreview(table)
        for row in preview.page(0, 100)["rows"]:
            selection = row["selections"]
            expected = [rule["id"] for rule in table["rules"]
                        if all(selection[axis] in values for axis, values in rule["selector"].items())]
            self.assertEqual([rule["id"] for rule in preview._matches(selection)], expected)
            for cell in row["cells"]:
                self.assertEqual(cell["matchedRuleIds"], [rule["id"] for rule in table["rules"]
                    if rule["id"] in expected and cell["outputId"] in rule["expectations"]])

    def test_large_ordinal_page_is_exact(self):
        table = dict(id="DT-LARGE", profileId="default", rules=[], outputs=[dict(id="out")],
                     axes=[dict(id=f"axis-{i:02}", partitions=[dict(id="0"), dict(id="1")])
                           for i in range(60)])
        preview = DecisionTablePreview(table)
        last = preview.page(2 ** 60 - 1, 20)
        self.assertEqual(last["total"], str(2 ** 60))
        self.assertEqual(len(last["rows"]), 1)
        self.assertEqual(set(last["rows"][0]["selections"].values()), {"1"})
        self.assertIsNone(last["next"])
        filtered = preview.page(2 ** 58 - 1, 20, {"axis-00": "1", "axis-01": "0"})
        self.assertEqual(filtered["total"], str(2 ** 58))
        self.assertEqual(filtered["rows"][0]["selections"]["axis-00"], "1")
        self.assertEqual(filtered["rows"][0]["selections"]["axis-01"], "0")
        self.assertIsNone(filtered["next"])
        self.assertEqual(filtered["rows"][0]["id"], case_id("DT-LARGE", "default", filtered["rows"][0]["selections"]))
        with self.assertRaises(ValueError):
            preview.page(0, 20, {"axis-00": "missing"})

    def test_ext148_cursor_after_empty_scan_above_js_integer_limit(self):
        table = dict(id="DT-CURSOR", profileId="default", rules=[], outputs=[dict(id="out")],
                     axes=[dict(id=f"axis-{i:02}", partitions=[dict(id="0"), dict(id="1")])
                           for i in range(60)])
        preview = DecisionTablePreview(table)
        start = 2 ** 59 + 1
        page = preview.page(start, 2, search="not-present")
        self.assertEqual(page["rows"], [])
        self.assertEqual(page["start"], str(start))
        self.assertEqual(page["next"], str(start + 1000))
        resumed = preview.page(int(page["next"]), 2)
        self.assertEqual(resumed["start"], str(start + 1000))
        self.assertEqual(resumed["next"], str(start + 1002))
        self.assertFalse(resumed["constraintsEvaluated"])

    def test_excessive_ordinal_space_rejected(self):
        table = dict(id="DT-LARGE", profileId="default", rules=[], outputs=[dict(id="out")],
                     axes=[dict(id=f"axis-{i}", partitions=[dict(id="0"), dict(id="1")])
                           for i in range(430)])
        with self.assertRaises(ValueError):
            DecisionTablePreview(table)

    def test_fifo_reference_and_paging(self):
        table = fifo_table()
        preview = DecisionTablePreview(table, verified_rule_ids=[r["id"] for r in table["rules"]])
        rows = []
        start = 0
        while True:
            page = preview.page(start, 5)
            rows.extend(page["rows"])
            if page["next"] is None:
                break
            start = int(page["next"])
        oracle = json.loads((Path(__file__).resolve().parents[1] / "fixtures/fifo-decision-reference.json").read_text(encoding="utf8"))
        self.assertEqual(len(rows), len(oracle["rows"]))
        actual = {}
        for row in rows:
            s = row["selections"]
            key = (int(s["rst"]), {"empty": 0, "middle": 4, "full": 8}[s["occ"]], int(s["wr"]), int(s["rd"]))
            self.assertTrue(all(c["specificationState"] == "defined" for c in row["cells"]))
            actual[key] = {c["outputId"]: int(c["expectationCandidates"][0]["value"]["value"]) for c in row["cells"]}
        for ref in oracle["rows"]:
            i = ref["input"]
            self.assertEqual(actual[(i["rst_n"], i["pre_occupancy"], i["wr_en"], i["rd_en"])], ref["expected"])

    def test_unverified_and_conflicting_rules(self):
        table = fifo_table()
        table["rules"].append(dict(id="EXTRA", selector={}, expectations={"wr_accept": literal(7)},
                                   priority=100, priorityAnchorRefs=[]))
        row = DecisionTablePreview(table).page(0, 1)["rows"][0]
        self.assertEqual(row["cells"][0]["specificationState"], "needs_review")
        self.assertTrue(row["cells"][0]["candidateConflict"])
        self.assertEqual(row["cells"][0]["gapKind"], "evidence_unconfirmed")
        ids = [r["id"] for r in table["rules"]]
        row = DecisionTablePreview(table, verified_rule_ids=ids).page(0, 1)["rows"][0]
        self.assertEqual(row["cells"][0]["specificationState"], "conflict")
        self.assertFalse(row["cells"][0]["candidateConflict"])
        table["rules"][-1]["priorityAnchorRefs"] = ["ANC-PRIORITY"]
        table["rules"][0]["priority"] = 0
        table["rules"][0]["priorityAnchorRefs"] = ["ANC-PRIORITY"]
        row = DecisionTablePreview(table, verified_rule_ids=ids).page(0, 1)["rows"][0]
        self.assertEqual(row["cells"][0]["expectationCandidates"][0]["value"]["value"], "7")

    def _states(self, table, verified=True):
        ids = [r["id"] for r in table["rules"]] if verified else ()
        preview = DecisionTablePreview(table, verified_rule_ids=ids)
        out = {}
        for row in preview.page(0, 100)["rows"]:
            for cell in row["cells"]:
                out[(tuple(row["selections"].values()), cell["outputId"])] = cell
        return out

    def test_priority_requires_unique_highest_rule_for_conflicting_values(self):
        table = fifo_table()
        table["rules"] = [
            dict(id="LOW", selector={}, expectations={"wr_accept": literal(0)},
                 priority=1, priorityAnchorRefs=["P"]),
            dict(id="HIGH1", selector={}, expectations={"wr_accept": literal(1)},
                 priority=2, priorityAnchorRefs=["P"]),
            dict(id="HIGH2", selector={}, expectations={"wr_accept": literal(1)},
                 priority=2, priorityAnchorRefs=["P"]),
        ]
        table["rules"][1]["expectations"]["wr_accept"]["sourceAnchorRefs"] = ["A"]
        table["rules"][2]["expectations"]["wr_accept"]["sourceAnchorRefs"] = ["B"]
        def first_cell():
            return DecisionTablePreview(table, verified_rule_ids=["LOW", "HIGH1", "HIGH2"]).page(0, 1)["rows"][0]["cells"][0]
        cell = first_cell()
        self.assertEqual(cell["specificationState"], "conflict")
        table["rules"][0]["expectations"]["wr_accept"] = literal(1)
        cell = first_cell()
        self.assertEqual(cell["specificationState"], "defined")
        self.assertEqual(cell["expectationCandidates"][0]["sourceAnchorRefs"], ["A", "ANC-SPEC", "B"])
        table["rules"][2]["expectations"]["wr_accept"] = literal(2)
        self.assertEqual(first_cell()["specificationState"], "conflict")

    def test_same_priority_expressions_with_different_text_conflict(self):
        table = fifo_table()
        table["rules"] = [
            dict(id="TOP1", selector={}, expectations={"wr_accept": dict(kind="expression", text="a", sourceAnchorRefs=["A"])},
                 priority=2, priorityAnchorRefs=["P"]),
            dict(id="TOP2", selector={}, expectations={"wr_accept": dict(kind="expression", text="b", sourceAnchorRefs=["B"])},
                 priority=2, priorityAnchorRefs=["P"]),
        ]
        cell = DecisionTablePreview(table, verified_rule_ids=["TOP1", "TOP2"]).page(0, 1)["rows"][0]["cells"][0]
        self.assertEqual(cell["specificationState"], "conflict")
        table["rules"][1]["priority"] = 3
        cell = DecisionTablePreview(table, verified_rule_ids=["TOP1", "TOP2"]).page(0, 1)["rows"][0]["cells"][0]
        self.assertEqual((cell["specificationState"], cell["expectationCandidates"][0]["text"]), ("defined", "b"))
        table["rules"][1]["priority"] = 2
        table["rules"][0]["expectations"]["wr_accept"] = dict(kind="expression", text="b", sourceAnchorRefs=["A"])
        cell = DecisionTablePreview(table, verified_rule_ids=["TOP1", "TOP2"]).page(0, 1)["rows"][0]["cells"][0]
        self.assertEqual(cell["specificationState"], "defined")

    def test_missing_rule_and_contradicting_rule_are_separate_controls(self):
        # D07 (#158, DT-AT-02 / DT-D03): run the controls separately; never mix missing / conflict / no priority basis.
        base = self._states(fifo_table())
        self.assertEqual({c["specificationState"] for c in base.values()}, {"defined"})
        # Control 1: remove one rule -> only that selection becomes a missing (unknown) cell.
        removed = fifo_table()
        gone = removed["rules"].pop(5)
        key = tuple(gone["selector"][a][0] for a in ("occ", "rd", "rst", "wr"))
        missing = self._states(removed)
        changed = {k for k in base if base[k]["specificationState"] != missing[k]["specificationState"]}
        self.assertEqual({k[0] for k in changed}, {key})
        for k in changed:
            self.assertEqual(missing[k]["specificationState"], "unknown")
            self.assertEqual(missing[k]["matchedRuleIds"], [])
        # Control 2: add a contradicting rule on a different selection -> conflict, never unknown.
        added = fifo_table()
        added["rules"].append(dict(id="EXTRA", selector={"occ": ["full"], "wr": ["1"]},
                                   expectations={"wr_accept": literal(9)}, priority=None, priorityAnchorRefs=[]))
        conflict = self._states(added)
        flagged = {k for k, c in conflict.items() if c["specificationState"] == "conflict"}
        self.assertTrue(flagged)
        self.assertEqual({k[1] for k in flagged}, {"wr_accept"})
        self.assertTrue(all(k[0][0] == "full" and k[0][3] == "1" for k in flagged))
        self.assertNotIn("unknown", {c["specificationState"] for c in conflict.values()})
        # Control 3: a priority number without a priority anchor is not a basis for resolution.
        for rule in added["rules"]:
            rule["priority"] = 100 if rule["id"] == "EXTRA" else 0
        no_basis = self._states(added)
        self.assertEqual({k for k, c in no_basis.items() if c["specificationState"] == "conflict"}, flagged)
        # Control 4: priority with an anchor on every rule resolves it, and the winner is the extra rule.
        for rule in added["rules"]:
            rule["priority"] = 100 if rule["id"] == "EXTRA" else 0
            rule["priorityAnchorRefs"] = ["ANC-PRIORITY"]
        resolved = self._states(added)
        self.assertEqual({k: c["expectationCandidates"][0]["value"]["value"] for k, c in resolved.items() if k in flagged},
                         {k: "9" for k in flagged})
        self.assertNotIn("conflict", {c["specificationState"] for c in resolved.values()})
        # Control 5: an agreeing duplicate is not a conflict.
        same = fifo_table()
        same["rules"].append(dict(same["rules"][0], id="DUP"))
        self.assertEqual({c["specificationState"] for c in self._states(same).values()}, {"defined"})
    def test_gap_kinds_keep_missing_unconfirmed_and_conflict_apart(self):
        # REM-026: three distinct gap kinds; none collapses into another.
        table = fifo_table()
        gone = table["rules"].pop(5)
        table["rules"].append(dict(id="EXTRA", selector={"occ": ["full"], "wr": ["1"]},
                                   expectations={"wr_accept": literal(9)}, priority=None, priorityAnchorRefs=[]))
        table["rules"].append(dict(id="MISS", selector=gone["selector"],
                                   expectations={"wr_accept": dict(kind="undefined", sourceAnchorRefs=["A"])},
                                   priority=None, priorityAnchorRefs=[]))
        ids = [r["id"] for r in table["rules"]]
        kinds = {c["specificationState"]: gap_kind(c["specificationState"]) for c in self._states(table).values()}
        self.assertEqual(kinds.get("conflict"), "conflict")
        self.assertEqual(kinds.get("undefined"), "spec_missing")
        self.assertIsNone(kinds.get("defined"))
        self.assertEqual({k for k, v in kinds.items() if v == "evidence_unconfirmed"} - {"unknown", "needs_review"}, set())
        unverified = self._states(table, verified=False)
        self.assertEqual({gap_kind(c["specificationState"]) for c in unverified.values()}, {"evidence_unconfirmed"})
        self.assertNotIn("conflict", {c["specificationState"] for c in unverified.values()})
        self.assertEqual(len({gap_kind(s) for s in ("undefined", "unknown", "conflict")}), 3)
        with self.assertRaises(KeyError):
            gap_kind("bogus")
        # The page response itself carries gapKind per cell, matching the state.
        cells = [c for r in DecisionTablePreview(table, verified_rule_ids=ids).page(0, 100)["rows"] for c in r["cells"]]
        self.assertTrue(all(c["gapKind"] == gap_kind(c["specificationState"]) for c in cells))
        self.assertEqual({c["gapKind"] for c in cells}, {None, "spec_missing", "evidence_unconfirmed", "conflict"})
        self.assertTrue(all(c["gapKind"] == "evidence_unconfirmed" for r in
                            DecisionTablePreview(table).page(0, 100)["rows"] for c in r["cells"]
                            if c["matchedRuleIds"]))

    def test_each_output_keeps_its_own_basis_and_expectation_kind(self):
        # D08 (#160, DT-AT-03/04 / DT-D02/D05): one row, many outputs; 0, bool false, X, Z, hold,
        # dont_care, undefined, unknown and text "0" stay different and keep their own anchors.
        def lit(kind_type, value, anchor):
            return dict(kind="literal", value=dict(type=kind_type, value=value), sourceAnchorRefs=[anchor])
        expectations = {
            "o_int": lit("integer", "0", "A-INT"), "o_bool": lit("bool", False, "A-BOOL"),
            "o_x": lit("bits", "x", "A-X"), "o_z": lit("bits", "z", "A-Z"), "o_text": lit("text", "0", "A-TEXT"),
            "o_hold": dict(kind="hold", sourceAnchorRefs=["A-HOLD"]),
            "o_dc": dict(kind="dont_care", sourceAnchorRefs=["A-DC"]),
            "o_undef": dict(kind="undefined", reason="searched spec: no statement", sourceAnchorRefs=["A-UNDEF"]),
            "o_unknown": dict(kind="unknown", reason="not reviewed", sourceAnchorRefs=["A-UNK"]),
        }
        table = dict(id="DT-KINDS", profileId="default", axes=[dict(id="a", partitions=[dict(id="0")])],
                     outputs=[dict(id=k) for k in expectations],
                     rules=[dict(id="R-" + k, selector={"a": ["0"]}, expectations={k: v},
                                 priority=None, priorityAnchorRefs=[]) for k, v in expectations.items()])
        preview = DecisionTablePreview(table, verified_rule_ids=[r["id"] for r in table["rules"]])
        cells = {c["outputId"]: c for c in preview.page(0, 1)["rows"][0]["cells"]}
        self.assertEqual(set(cells), set(expectations))
        for key, expected in expectations.items():
            candidate = cells[key]["expectationCandidates"]
            self.assertEqual(candidate, [expected], key)                 # nothing converted or merged
            self.assertEqual(cells[key]["matchedRuleIds"], ["R-" + key])  # its own rule only
            self.assertEqual(candidate[0]["sourceAnchorRefs"], expectations[key]["sourceAnchorRefs"])
        states = {k: c["specificationState"] for k, c in cells.items()}
        self.assertEqual(states["o_undef"], "undefined")
        self.assertEqual(states["o_unknown"], "unknown")
        self.assertEqual({v for k, v in states.items() if k not in ("o_undef", "o_unknown")}, {"defined"})
        # Equal-looking values of different kinds/types disagree instead of collapsing into one.
        for left, right, state in (("o_int", "o_bool", "conflict"), ("o_int", "o_text", "conflict"),
                                   ("o_x", "o_z", "conflict"), ("o_int", "o_hold", "conflict"),
                                   ("o_int", "o_undef", "conflict"),
                                   ("o_dc", "o_hold", "needs_review"), ("o_undef", "o_unknown", "needs_review")):
            pair = dict(table, outputs=[dict(id="o")], rules=[
                dict(id="L", selector={}, expectations={"o": expectations[left]}, priority=None, priorityAnchorRefs=[]),
                dict(id="R", selector={}, expectations={"o": expectations[right]}, priority=None, priorityAnchorRefs=[])])
            cell = DecisionTablePreview(pair, verified_rule_ids=["L", "R"]).page(0, 1)["rows"][0]["cells"][0]
            self.assertEqual(cell["specificationState"], state, (left, right))

    def test_output_links_are_scoped_to_reviewed_rule_and_output(self):
        table = fifo_table()
        rule = table['rules'][0]
        output = next(iter(rule['expectations']))
        links = {(rule['id'], output): dict(obligationRefs=['OB'], traceRefs=['TR'])}
        preview = DecisionTablePreview(table, verified_rule_outputs=[(rule['id'], output)], output_links=links)
        rows = preview.page(0, 100)['rows']
        cells = [c for row in rows for c in row['cells'] if c['outputId'] == output and rule['id'] in c['matchedRuleIds']]
        self.assertTrue(cells)
        self.assertTrue(all(c['obligationRefs'] == ['OB'] and c['verificationState'] == 'not_run' for c in cells))
        unreviewed = DecisionTablePreview(table, output_links=links).page(0, 100)['rows']
        self.assertTrue(all(not c['obligationRefs'] for row in unreviewed for c in row['cells']))

    def test_verification_state_follows_obligation_trace_and_evidence_links(self):
        def refs(obligation=(), trace=(), evidence=()):
            return dict(obligationRefs=list(obligation), traceRefs=list(trace), evidenceRefs=list(evidence))
        self.assertEqual(verification_state(refs()), "unassigned")
        self.assertEqual(verification_state(refs(obligation=["OBL-1"])), "unlinked")
        self.assertEqual(verification_state(refs(obligation=["OBL-1"], trace=["RTL-1"])), "not_run")
        self.assertEqual(verification_state(refs(["OBL-1"], ["RTL-1"], ["EV-1"])), "evidence_recorded")
        self.assertEqual(verification_state(refs(trace=["RTL-1"], evidence=["EV-1"])), "unassigned")

    def test_each_cell_reports_unassigned_verification_without_links(self):
        rows = DecisionTablePreview(fifo_table(), verified_rule_ids=[r["id"] for r in fifo_table()["rules"]]).page(0, 3)["rows"]
        for row in rows:
            for cell in row["cells"]:
                self.assertEqual(cell["verificationState"], "unassigned")
                self.assertEqual((cell["obligationRefs"], cell["traceRefs"], cell["evidenceRefs"]), ([], [], []))

    def test_api_contract_names_the_three_gap_states(self):
        api = json.loads((Path(__file__).resolve().parents[2] / "contracts/api/openapi.json").read_text(encoding="utf8"))
        cell = (api["paths"]["/api/v1/decision-preview"]["get"]["responses"]["200"]["content"]["application/json"]
                ["schema"]["properties"]["rows"]["items"]["properties"]["cells"]["items"]["properties"])
        self.assertEqual(set(cell["gapKind"]["enum"]) - {None}, {"spec_missing", "evidence_unconfirmed", "conflict"})
        self.assertEqual(set(cell["specificationState"]["enum"]),
                         {"defined", "undefined", "unknown", "needs_review", "conflict"})
        table = fifo_table()
        page = DecisionTablePreview(table, verified_rule_ids=[r["id"] for r in table["rules"]]).page(0, 100)
        for row in page["rows"]:
            for c in row["cells"]:
                self.assertIn(c["specificationState"], cell["specificationState"]["enum"])
                self.assertIn(c["gapKind"], cell["gapKind"]["enum"])

    def test_identity_ignores_display_order_and_rejects_invalid_selector(self):
        self.assertEqual(case_id("DT", "default", {"B": "Y", "A": "X"}),
                         case_id("DT", "default", {"A": "X", "B": "Y"}))
        table = fifo_table()
        table["rules"][0]["selector"]["missing"] = ["X"]
        with self.assertRaises(ValueError):
            DecisionTablePreview(table)

    def _oracle_rows(self):
        oracle = json.loads((Path(__file__).resolve().parents[1] / "contracts/fifo-decision-oracle.json").read_text(encoding="utf8"))
        return oracle["rows"]

    def _actual_by_oracle_id(self, table=None):
        table = table or fifo_table()
        preview = DecisionTablePreview(table, verified_rule_ids=[r["id"] for r in table["rules"]])
        actual = {}
        for row in preview.page(0, 100)["rows"]:
            s = row["selections"]
            actual[f"FIFO-DT-{s['rst']}-{s['occ']}-{s['wr']}-{s['rd']}"] = {
                c["outputId"]: int(c["expectationCandidates"][0]["value"]["value"]) for c in row["cells"]}
        return actual

    def test_contract_oracle_matches_all_24_rows_by_row_key(self):
        oracle = self._oracle_rows()
        actual = self._actual_by_oracle_id()
        self.assertEqual(len(oracle), 24)
        self.assertEqual(set(actual), {r["id"] for r in oracle})
        for ref in oracle:
            self.assertEqual(actual[ref["id"]], ref["expected"], ref["id"])
        fixture = json.loads((Path(__file__).resolve().parents[1] / "fixtures/fifo-decision-reference.json").read_text(encoding="utf8"))
        self.assertEqual(fixture["rows"], oracle)

    def test_contract_oracle_reset_released_12_rows(self):
        oracle = self._oracle_rows()
        released = [r for r in oracle if r["input"]["rst_n"] == 1]
        reset = [r for r in oracle if r["input"]["rst_n"] == 0]
        self.assertEqual((len(released), len(reset)), (12, 12))
        actual = self._actual_by_oracle_id()
        for ref in released:
            self.assertEqual(actual[ref["id"]], ref["expected"], ref["id"])
        for ref in reset:
            self.assertEqual(actual[ref["id"]], dict(wr_accept=0, rd_accept=0, post_occupancy=0, post_rd_valid=0))
        both = {r["input"]["pre_occupancy"]: r["expected"] for r in released
                if r["input"]["wr_en"] == r["input"]["rd_en"] == 1}
        pick = lambda e: (e["wr_accept"], e["rd_accept"], e["post_occupancy"])
        self.assertEqual((pick(both[8]), pick(both[0]), pick(both[4])), ((0, 1, 7), (1, 0, 1), (1, 1, 4)))

    def test_oracle_comparison_detects_mutated_rule(self):
        table = fifo_table()
        table["rules"][5]["expectations"]["post_occupancy"] = literal(99)
        values = self._actual_by_oracle_id(table)
        self.assertEqual(sum(values[r["id"]] != r["expected"] for r in self._oracle_rows()), 1)


if __name__ == "__main__":
    unittest.main()
