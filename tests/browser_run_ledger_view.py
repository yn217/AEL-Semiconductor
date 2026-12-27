"""Focused browser component smoke using a real temporary RunLedger."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright, expect
from browser_pattern_sections import fixture_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from run_ledger import RunLedger


def ledger_view(ledger, task):
    def rows(sql):
        return [dict(row) for row in ledger.db.execute(sql, (task,))]
    state = ledger.db.execute("SELECT state,lease_gen FROM tasks WHERE task_id=?", (task,)).fetchone()
    return dict(initialized=True, state=state["state"], generation=state["lease_gen"],
                remaining=ledger.remaining(task),
                committed=rows("SELECT key,digest FROM results WHERE task_id=?"),
                staged=rows("SELECT s.attempt_id,s.key,s.digest FROM staging s JOIN attempts a USING(attempt_id) WHERE a.task_id=?"),
                attempts=rows("SELECT * FROM attempts WHERE task_id=?"),
                checkpoints=rows("SELECT * FROM checkpoints WHERE task_id=?"))


def main():
    with TemporaryDirectory() as tmp:
        ledger = RunLedger(Path(tmp) / "run.sqlite3")
        try:
            ledger.create_plan("P", "digest", {
                "T1": dict(scope_digest="scope", obligations=[f"K{i:02}" for i in range(30)]),
                "T2": dict(scope_digest="scope", obligations=["OTHER"]),
            })
            _, attempt, generation = ledger.lease("worker", now=1, ttl=100, task_id="T1")
            ledger.start(attempt, generation)
            ledger.stage_result(attempt, {"K00": "private output"})
            first, second = ledger_view(ledger, "T1"), ledger_view(ledger, "T2")
        finally:
            ledger.close()
        with fixture_server() as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(url)
                page.evaluate("""async data => {
                  const {renderRunLedger}=await import('/services/run-ledger-view.mjs')
                  const host=document.createElement('section');host.id='run-smoke'
                  document.body.prepend(host)
                  window.showTestLedger=(data,task)=>renderRunLedger(host,data,task)
                  window.showTestLedger(data,'T1')
                }""", first)
                host = page.locator("#run-smoke")
                expect(host.get_by_text("Task T1", exact=False)).to_be_visible()
                host.get_by_label("台帳の表示対象").select_option("staged")
                host.get_by_role("button", name="K00", exact=False).click()
                expect(host.locator("pre")).to_contain_text("K00")
                expect(host.locator("pre")).not_to_contain_text("private output")
                host.get_by_label("台帳の表示対象").select_option("remaining")
                host.get_by_role("button", name="次へ").click()
                expect(host.get_by_role("button", name="K29")).to_be_visible()
                page.evaluate("data => window.showTestLedger(data,'T2')", second)
                expect(host.get_by_text("Task T2", exact=False)).to_be_visible()
                expect(host.get_by_role("button", name="OTHER")).to_be_visible()
                expect(host.get_by_role("button", name="K29")).to_have_count(0)
                # The production planner also imports the component.
                page.locator("#ai-planner-open").evaluate("(button) => button.click()")
                planner = page.get_by_role("dialog", name="AIタスク計画")
                expect(planner).to_be_visible()
                planner.get_by_text("永続実行台帳・再開").click()
                expect(planner.locator("[data-run-ledger]")).to_be_attached()
                planner.get_by_role("button", name="閉じる").click()
                assert not errors, errors
            finally:
                browser.close()


if __name__ == "__main__":
    main()
