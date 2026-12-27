"""DT-AT-01 / DT-AT-03 / DT-AT-04: decision table UI checked against independent expectations."""
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve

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
        rows[tr.get_attribute("data-case-id")] = dict(zip(headers, tr.locator("td").all_inner_texts()))
    return rows


def collect_all_pages(dialog):
    seen = {}
    while True:
        seen.update(read_rows(dialog))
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
    if value.startswith("integer: "):
        literal = value[len("integer: "):]
        assert literal.lstrip("-").isdigit(), text
        return int(literal)
    assert value in EXPRESSIONS, text
    return EXPRESSIONS[value](pre)


def check_fifo_rows(page, dialog):
    rows = collect_all_pages(dialog)
    assert len(rows) == len(ORACLE["rows"]) == 24, (len(rows), len(ORACLE["rows"]))
    by_input = {}
    for ref in ORACLE["rows"]:
        i = ref["input"]
        by_input[(i["rst_n"], i["pre_occupancy"], i["wr_en"], i["rd_en"])] = ref
    matched = set()
    expression_cells = 0
    for row in rows.values():
        pre = PRE_BY_OCC[row["occ"]]
        key = (int(row["rst"]), pre, int(row["wr"]), int(row["rd"]))
        ref = by_input[key]
        matched.add(ref["id"])
        for output, expected in ref["expected"].items():
            text = row[output]
            state = text.partition(" · ")[0]
            assert state == FIFO_INITIAL_STATE, (ref["id"], output, text)
            assert type(expected) is int, (ref["id"], output, expected)
            if not text.partition(" · ")[2].startswith("integer: "):
                expression_cells += 1
            assert shown_value(text, pre) == expected, (ref["id"], output, text, expected)
    assert len(matched) == 24, matched
    print(f"expression-shown cells evaluated against oracle: {expression_cells}")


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
    "o_text": "text: 0", "o_hold": "hold", "o_dc": "dont_care",
    "o_undef": "undefined · searched spec: no statement", "o_unknown": "unknown · not reviewed",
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
        check(page, open_dialog(page))
    finally:
        server.shutdown()
        thread.join()


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            with TemporaryDirectory() as folder:
                project = Path(folder) / "fifo"
                shutil.copytree(ROOT / "examples/sync_fifo", project,
                                ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
                run_scenario(browser, project, check_fifo_rows)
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
