"""Compare missing rules and conflicting rules in isolated FIFO workbenches."""
import copy
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_decision_oracle_ui import ROOT, read_rows, run_scenario


def check(page, dialog, scenario):
    rows = read_rows(dialog)
    matches = [key for key, row in rows.items()
               if (row.get("rst"), row.get("occ"), row.get("wr"), row.get("rd")) == ("1", "empty", "0", "0")]
    assert len(matches) == 1, rows
    row = dialog.locator('tr[data-case-id="' + matches[0] + '"]')
    headers = dialog.locator("thead th").all_inner_texts()
    row.locator("td").nth(headers.index("wr_accept")).locator("button").click()
    detail = dialog.locator("[data-detail]")
    if scenario == "missing":
        expect(detail).to_contain_text("一致する規則はありません")
        expect(detail).not_to_contain_text("期待値が競合しています")
    else:
        expect(detail).to_contain_text("期待値が競合")
        expect(detail).not_to_contain_text("一致する規則はありません")
        dialog.get_by_role("button", name="この出力の規則・根拠を比較").click()
        comparison = page.get_by_role("dialog", name="適用規則の比較")
        expect(comparison).to_contain_text("優先順位の根拠が不足")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            for scenario in ("missing", "conflict"):
                with TemporaryDirectory() as folder:
                    project = Path(folder) / "fifo"
                    shutil.copytree(ROOT / "examples/sync_fifo", project,
                                    ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
                    path = project / "analysis/decision-table-preview.json"
                    table = json.loads(path.read_text(encoding="utf8"))
                    rule = next(r for r in table["rules"] if r["id"] == "ROW-0")
                    if scenario == "missing":
                        table["rules"].remove(rule)
                    else:
                        competing = copy.deepcopy(rule)
                        competing["id"] = "ROW-0-CONFLICT"
                        competing["priority"] = 10
                        competing["expectations"]["wr_accept"]["value"]["value"] = "1"
                        table["rules"].append(competing)
                    path.write_text(json.dumps(table, ensure_ascii=False), encoding="utf8")
                    run_scenario(browser, project, lambda page, dialog: check(page, dialog, scenario)
                                 or None)
        finally:
            browser.close()
    print("PASS: missing rule, conflicting rule and unsupported priority displayed separately")


if __name__ == "__main__":
    main()
