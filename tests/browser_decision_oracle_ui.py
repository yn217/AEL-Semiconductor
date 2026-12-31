"""DT-AT-01 / DT-AT-03 / DT-AT-04: compare the decision UI with the specification.

For actual RTL comparison, first run tests/run_fifo_decisions.py --report FILE,
then run this script with --rtl-report FILE --comparison-report OUTPUT.
The comparison rejects reports whose input file hashes no longer match.
"""
import json
import argparse
from hashlib import sha256
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from fifo_decision_comparison import rtl_rows

ORACLE = json.loads((ROOT / "tests/contracts/fifo-decision-oracle.json").read_text(encoding="utf-8"))
PRE_BY_OCC = {"empty": 0, "middle": 4, "full": 8}
FIFO_INITIAL_STATE = "根拠未確認"


def open_dialog(page):
    page.locator("details:has(#decision-preview-open) > summary").click()
    page.locator("#decision-preview-open").click()
    dialog = page.get_by_role("dialog", name="決定表の候補評価")
    expect(dialog.locator("tbody td button").first).to_be_visible(timeout=30000)
    return dialog


def read_rows(dialog):
    headers = dialog.locator("thead th").all_inner_texts()
    rows = {}
    trs = dialog.locator("tbody tr")
    for i in range(trs.count()):
        tr = trs.nth(i)
        case_id = tr.get_attribute("data-case-id")
        if not case_id or case_id in rows:
            raise ValueError('Missing or duplicate UI case ID')
        rows[case_id] = dict(zip(headers, tr.locator("td").all_inner_texts()))
    return rows


def collect_all_pages(dialog):
    seen = {}
    while True:
        page_rows = read_rows(dialog)
        if seen.keys() & page_rows.keys():
            raise ValueError('Duplicate UI case ID across pages')
        seen.update(page_rows)
        following = dialog.locator("[data-next]")
        if following.is_disabled():
            return seen
        first = dialog.locator("tbody tr").first.get_attribute("data-case-id")
        following.click()
        expect(dialog.locator("tbody tr").first).not_to_have_attribute("data-case-id", first, timeout=30000)


# The viewer shows expression text as written in the table; the oracle side evaluates only these
# three expressions, as they appear in analysis/decision-table-preview.json.
EXPRESSIONS = {"pre": lambda pre: pre, "pre-1": lambda pre: pre - 1, "pre+1": lambda pre: pre + 1}


def shown_value(text, pre):
    state, separator, value = text.partition(" · ")
    assert separator and state, text
    value = value.removeprefix("式 [expression]: ")
    if value.startswith("integer: "):
        literal = value[len("integer: "):]
        assert literal.lstrip("-").isdigit(), text
        return int(literal)
    assert value in EXPRESSIONS, text
    return EXPRESSIONS[value](pre)



def check_fifo_rows(page, dialog, measured=None):
    rows = collect_all_pages(dialog)
    assert len(rows) == len(ORACLE["rows"]) == 24, (len(rows), len(ORACLE["rows"]))
    assert sum(int(row['rst']) == 1 for row in rows.values()) == 12
    assert sum(int(row['rst']) == 0 for row in rows.values()) == 12
    by_input = {}
    for ref in ORACLE["rows"]:
        i = ref["input"]
        by_input[(i["rst_n"], i["pre_occupancy"], i["wr_en"], i["rd_en"])] = ref
    matched = set()
    comparison = []
    expression_cells = 0
    for ui_id, row in rows.items():
        pre = PRE_BY_OCC[row["occ"]]
        key = (int(row["rst"]), pre, int(row["wr"]), int(row["rd"]))
        ref = by_input[key]
        matched.add(ref["id"])
        if measured is not None:
            comparison.append(dict(uiCaseId=ui_id, oracleId=ref['id'], input=ref['input'],
                                   requirementRefs=ref['requirementRefs'], expected=ref['expected'],
                                   rtlObserved=measured[ref['id']]['observed'],
                                   uiText={output: row[output] for output in ref['expected']}))
        for output, expected in ref["expected"].items():
            text = row[output]
            state = text.partition(" · ")[0]
            assert state == FIFO_INITIAL_STATE, (ref["id"], output, text)
            assert type(expected) is int, (ref["id"], output, expected)
            if not text.partition(" · ")[2].startswith("integer: "):
                expression_cells += 1
            assert shown_value(text, pre) == expected, (ref["id"], output, text, expected)
            if measured is not None:
                assert shown_value(text, pre) == measured[ref['id']]['observed'][output], (ref['id'], output, text)
    assert len(matched) == 24, matched
    print(f"expression-shown cells evaluated against oracle: {expression_cells}")
    return comparison


def kinds_table():
    def lit(kind_type, value, anchor):
        return dict(kind="literal", value=dict(type=kind_type, value=value), sourceAnchorRefs=[anchor])
    expectations = {
        "o_int": lit("integer", "0", "ANC-SPEC-001"), "o_bool": lit("bool", False, "ANC-SPEC-002"),
        "o_x": lit("bits", "x", "ANC-SPEC-003-A"), "o_z": lit("bits", "z", "ANC-SPEC-004"),
        "o_text": lit("text", "0", "ANC-SPEC-005"),
        "o_hold": dict(kind="hold", sourceAnchorRefs=["ANC-SPEC-006"]),
        "o_dc": dict(kind="dont_care", sourceAnchorRefs=["ANC-SPEC-007"]),
        "o_undef": dict(kind="undefined", reason="searched spec: no statement", sourceAnchorRefs=["ANC-SPEC-008"]),
        "o_unknown": dict(kind="unknown", reason="not reviewed", sourceAnchorRefs=["ANC-SPEC-002"]),
    }
    table = dict(id="DT-UI-KINDS", profileId="default", title="UI kinds check",
                 axes=[dict(id="a", partitions=[dict(id="0")])],
                 outputs=[dict(id=k) for k in expectations],
                 rules=[dict(id="R-" + k, selector={"a": ["0"]}, expectations={k: v},
                             priority=None, priorityAnchorRefs=[], sourceAnchorRefs=[v["sourceAnchorRefs"][0]])
                        for k, v in expectations.items()])
    return table, expectations


KIND_VALUES = {
    "o_int": "integer: 0", "o_bool": "bool: false", "o_x": "bits: x", "o_z": "bits: z",
    "o_text": "text: 0", "o_hold": "保持 [hold]", "o_dc": "不問 [dont_care]",
    "o_undef": "仕様未定義 [undefined] · searched spec: no statement",
    "o_unknown": "未判定 [unknown] · not reviewed",
}
APPROVED_PREFIX = {output: "記述あり" for output in KIND_VALUES}
APPROVED_PREFIX.update(o_undef="仕様欠落", o_unknown="根拠未確認")


def approve_each_output(page, dialog):
    for index in range(len(KIND_VALUES)):
        dialog.locator("tbody td button").nth(index).click()
        dialog.locator("[data-detail] button", has_text="規則をレビュー").first.click()
        review = page.get_by_role("dialog", name="決定規則の候補レビュー")
        expect(review.locator("[data-rule] pre")).to_be_visible()
        review.locator("[data-reviewer]").fill("test-reviewer")
        review.locator("[data-reason]").fill("Kind display check")
        review.locator("[data-approve]").click()
        expect(review).not_to_be_visible()


def check_kinds_row(page, dialog):
    rows = read_rows(dialog)
    assert len(rows) == 1, rows
    for output, value in KIND_VALUES.items():
        assert next(iter(rows.values()))[output] == f"根拠未確認 · {value}", output
    approve_each_output(page, dialog)
    row = next(iter(read_rows(dialog).values()))
    for output, value in KIND_VALUES.items():
        assert row[output] == f"{APPROVED_PREFIX[output]} · {value}", (output, row[output])
    assert {row[o].partition(" · ")[0] for o in KIND_VALUES} == {"記述あり", "仕様欠落", "根拠未確認"}
    dialog.locator("tbody td button").nth(list(KIND_VALUES).index("o_undef")).click()
    expect(dialog.locator("[data-detail]")).to_contain_text("未定義", timeout=30000)
    expect(dialog.locator("[data-detail]")).to_contain_text("仕様欠落")
    for output, anchor, other in (("o_int", "ANC-SPEC-001", "ANC-SPEC-002"),
                                  ("o_bool", "ANC-SPEC-002", "ANC-SPEC-001")):
        dialog.locator("tbody td button").nth(list(KIND_VALUES).index(output)).click()
        expect(dialog.locator("[data-detail]")).to_contain_text(anchor)
        expect(dialog.locator("[data-detail]")).not_to_contain_text(other)


def check_excluded_case(page, dialog):
    row = dialog.locator("tbody tr").first
    case_id = row.get_attribute("data-case-id")
    row.locator("td button").first.click()
    detail = dialog.locator("[data-detail]")
    detail.get_by_label("適用範囲").select_option("excluded")
    detail.get_by_label("根拠 Anchor ID（カンマ区切り）").fill("ANC-SPEC-001")
    detail.get_by_label("確認者").fill("test-reviewer")
    detail.get_by_label("判定理由").fill("Isolated display verification")
    with page.expect_response(lambda r: "/api/v1/decision-case-review" in r.url
                              and r.request.method == "POST") as response:
        detail.get_by_role("button", name="原文確認後に承認して記録").click()
    assert response.value.ok, response.value.status
    expect(dialog.locator('tr[data-case-id="' + case_id + '"]')).to_contain_text("承認済み対象外")


def serve_project(project):
    server = serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
    server.project = project
    server.state = serve.State(server)
    server.state.refresh()
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def run_scenario(browser, project, check):
    server, thread = serve_project(project)
    try:
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        return check(page, open_dialog(page))
    finally:
        server.shutdown()
        thread.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rtl-report', type=Path, help='Compare the UI with a fresh Verilator decision report')
    parser.add_argument('--comparison-report', type=Path, help='Write the row-by-row UI and RTL comparison')
    parser.add_argument('--decision-only', action='store_true', help='Check the 12/24 rows and the changed-value control only')
    parser.add_argument('--kinds-only', action='store_true', help='Check per-output values and source anchors only')
    parser.add_argument('--scope-only', action='store_true', help='Check reviewed excluded case display only')
    args = parser.parse_args()
    if args.comparison_report and not args.rtl_report:
        parser.error('--comparison-report requires --rtl-report')
    report = json.loads(args.rtl_report.read_text(encoding='utf8')) if args.rtl_report else None
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            if args.scope_only:
                with TemporaryDirectory() as folder:
                    project = Path(folder) / "fifo"
                    shutil.copytree(ROOT / "examples/sync_fifo", project,
                                    ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
                    run_scenario(browser, project, check_excluded_case)
                print("PASS: reviewed excluded case display")
                return
            if args.kinds_only:
                with TemporaryDirectory() as folder:
                    project = Path(folder) / "kinds"
                    shutil.copytree(ROOT / "examples/sync_fifo", project,
                                    ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
                    table, _ = kinds_table()
                    (project / "analysis/decision-table-preview.json").write_text(
                        json.dumps(table, ensure_ascii=False), encoding="utf8")
                    run_scenario(browser, project, check_kinds_row)
                print("PASS: per-output values and source anchors")
                return
            with TemporaryDirectory() as folder:
                project = Path(folder) / "fifo"
                shutil.copytree(ROOT / "examples/sync_fifo", project,
                                ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
                measured = rtl_rows(report, project) if report else None
                comparison = run_scenario(browser, project, lambda page, dialog: check_fifo_rows(page, dialog, measured))
            if report:
                if args.comparison_report:
                    args.comparison_report.write_text(json.dumps(dict(tool=report['tool'],
                        rtlReportSha256=sha256(args.rtl_report.read_bytes()).hexdigest(),
                        decisionBasis=report['decisionBasis'], runnerInputs=report['inputSha256'],
                        rows=comparison), ensure_ascii=False, indent=2) + '\n',
                        encoding='utf8')
                print('PASS: UI 24 rows match the pinned RTL observations and specification oracle')
                return
            with TemporaryDirectory() as folder:
                project = Path(folder) / "mutated"
                shutil.copytree(ROOT / "examples/sync_fifo", project,
                                ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
                path = project / "analysis/decision-table-preview.json"
                table = json.loads(path.read_text(encoding="utf-8"))
                table["rules"][5]["expectations"]["post_occupancy"] = dict(
                    kind="literal", value=dict(type="integer", value="99"), sourceAnchorRefs=["ANC-SPEC-005"])
                path.write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
                try:
                    run_scenario(browser, project, check_fifo_rows)
                except AssertionError:
                    print("negative: mutated UI value detected by oracle comparison")
                else:
                    raise SystemExit("mutated decision table was not detected")
            if args.decision_only:
                print('PASS: UI 12/24-row specification comparison and changed-value control')
                return
            with TemporaryDirectory() as folder:
                project = Path(folder) / "kinds"
                shutil.copytree(ROOT / "examples/sync_fifo", project,
                                ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
                table, _ = kinds_table()
                (project / "analysis/decision-table-preview.json").write_text(
                    json.dumps(table, ensure_ascii=False), encoding="utf-8")
                run_scenario(browser, project, check_kinds_row)
        finally:
            browser.close()
    print("PASS: UI 24-row oracle comparison and per-output kind display")


if __name__ == "__main__":
    main()
