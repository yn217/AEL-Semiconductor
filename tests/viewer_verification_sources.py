"""Focused browser check for registered verification source links."""
from pathlib import Path
import os
import json
import hashlib
import shutil
import sys
import tempfile
import threading
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
from run_fifo_sim import register


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        fixture = project / ".sael/patterns/VP-FIFO-002-01.json"
        report = "verif/fixture_hits.json"
        (project / report).write_text(json.dumps(dict(metric="posedge_antecedent_hits",
                                                      counts={"a_empty_reject": 0})), encoding="utf-8")
        register(project, "ART-FIXTURE-HITS", "coverage", report)
        (project / "verif/fixture.log").write_text("fixture checkpoint failure", encoding="utf-8")
        register(project, "ART-FIXTURE-LOG", "log", "verif/fixture.log")
        pattern = json.loads(fixture.read_text(encoding="utf-8"))
        pattern["expected"][0]["expected"] = "未確定"
        pattern["expected"].extend(dict(pattern["expected"][0], id=f"CP-{i:02}") for i in range(3, 14))
        fixture.write_text(json.dumps(pattern, ensure_ascii=False), encoding="utf-8")
        for tid in ("TR-CP-002-01-CP-01", "TR-SB-FIFO-002-01-CP-01"):
            trace_path = project / ".sael/traces" / (tid + ".json")
            trace = json.loads(trace_path.read_text(encoding="utf-8"))
            trace["role"] = "DRIVER"
            trace_path.write_text(json.dumps(trace, ensure_ascii=False), encoding="utf-8")
        for i in range(1, 52):
            tid = f"TR-Z-MONITOR-{i:03}"
            (trace_path.parent / (tid + ".json")).write_text(
                json.dumps(dict(trace, id=tid, title=tid, role="MONITOR")), encoding="utf-8")
        code = ("class seq extends uvm_sequence; task body(); start_item(req); finish_item(req); "
                + "tick(); " * 40 + "start_item(last_req); endtask endclass")
        (project / "verif/fixture_seq.sv").write_bytes(code.encode())
        register(project, "ART-SEQ", "uvm", "verif/fixture_seq.sv")
        digest = hashlib.sha256(code.encode()).hexdigest()
        anchor = dict(schemaVersion=1, revision=1, lifecycle="draft", owner="fixture", kind="Anchor",
                      id="ANC-SEQ", title="seq", artifact="ART-SEQ", anchorKind="range",
                      locator=dict(type="range", textHash=digest), snapshot=dict(contentHash=digest,
                      span=dict(startLine=1, startColumn=1, endLine=1, endColumn=len(code)+1)))
        (project / ".sael/anchors/ANC-SEQ.json").write_text(json.dumps(anchor), encoding="utf-8")
        (trace_path.parent / "TR-SEQ.json").write_text(json.dumps(dict(trace, id="TR-SEQ", role="SEQUENCE",
            to=dict(id="ART-SEQ"), anchors=[dict(anchorId="ANC-SEQ", role="check", order=0)])), encoding="utf-8")
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.daemon_threads = True
            server.project = project
            from sael.verification.sva_adapter import inspect_bytes
            server.state = serve.State(server)
            model = server.state.refresh()
            instances = []
            for i, row in enumerate(inspect_bytes(model.sources["ART-SVA"].path.read_bytes())["items"]):
                if row["kind"] != "assert":
                    continue
                ref = f"FIXTURE-{i}"
                instances.append(dict(artifactId="ART-SVA", span=row["span"], toolSemanticsRef="fixture-rule",
                    instance=dict(instanceRef=ref, kind="assert", profileId=model.profile),
                    summary=dict(runId="FIXTURE-EMPTY", assertionInstanceRef=ref, toolSemanticsRef="fixture-rule",
                        profileId=model.profile, snapshotId=model.snapshot_id, attemptCount=100,
                        nonvacuousPassCount=0, vacuousCount=100, failCount=0, disabledCount=0, pendingCount=0)))
            path = project / "analysis/sva-attempts.json"
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(dict(snapshotId=model.snapshot_id, profileId=model.profile,
                                            instances=instances)), encoding="utf-8")
            threading.Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                button = page.locator("#verification-sources-open")
                expect(button).to_be_attached(timeout=30000)
                for menu in button.locator("xpath=ancestor::details").all():
                    if not menu.evaluate("e => e.open"):
                        menu.locator("summary").first.click()
                button.click()
                dialog = page.get_by_role("dialog", name="検証実装の根拠")
                dialog.locator("[data-pattern]").fill("VP-FIFO-002-01")
                dialog.get_by_role("button", name="表示", exact=True).click()
                expect(dialog.locator("[data-rows]")).to_contain_text("TR-CP-002-01-CP-01", timeout=30000)
                dialog.get_by_label("必要 role の種別").select_option("handshake")
                roles = dialog.locator("[data-roles]")
                roles.get_by_role("button", name="義務単位の実装網羅率").click()
                expect(roles).to_contain_text("暫定集計", timeout=15000)
                decision = roles.locator("details").first
                decision.locator("summary").first.click()
                decision.get_by_role("textbox").fill("対象外であることを確認")
                roles.get_by_role("button", name="義務単位の実装網羅率").click()
                expect(decision.get_by_role("textbox")).to_have_value("対象外であることを確認")
                expect(dialog).to_contain_text("未保存の判断 1 件")
                decision.get_by_text("必要な意味確認と関連").click()
                decision.get_by_role("button", name="次のチェックポイント").click()
                expect(decision.get_by_role("button", name="CP-13 · DRIVER")).to_be_visible()
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    out = Path("evidence/browser/verification-checkpoint-pages")
                    out.mkdir(parents=True, exist_ok=True)
                    for theme in ("light", "dark"):
                        page.evaluate("(light)=>document.body.classList.toggle('light',light)", theme == "light")
                        decision.screenshot(path=str(out / (theme + ".png")))
                decision.get_by_role("button", name="前のチェックポイント").click()
                decision.get_by_role("button", name="CP-01 · DRIVER").click()
                expect(roles).to_contain_text("CP-01 · DRIVER ·")
                decision.get_by_role("button", name="除外", exact=True).click()
                expect(roles).to_contain_text("実装判断 · EXCLUDE", timeout=15000)
                expect(dialog).not_to_contain_text("未保存の判断")
                filters = roles.get_by_label("義務の絞り込み")
                filters.select_option("remaining")
                expect(roles).to_contain_text("絞り込み結果")
                expect(roles).not_to_contain_text("実装判断 · EXCLUDE")
                filters.select_option("missing")
                expect(roles).to_contain_text("実装判断 · EXCLUDE")
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    out = Path("evidence/browser/verification-obligation-coverage")
                    out.mkdir(parents=True, exist_ok=True)
                    for theme in ("light", "dark"):
                        page.evaluate("(light)=>document.body.classList.toggle('light',light)", theme == "light")
                        roles.screenshot(path=str(out / (theme + ".png")))
                roles.get_by_role("row").filter(has_text="DRIVER").get_by_role("button", name="関連を確認").click()
                expect(roles).to_contain_text("CP-01 · DRIVER", timeout=15000)
                roles.get_by_role("button", name="TR-CP-002-01-CP-01", exact=False).click()
                review = dialog.locator("[data-review]")
                expect(review).to_contain_text("CP-01 · DRIVER · 1 / 2")
                review.get_by_role("button", name="対応する実行結果を確認").click()
                expect(review.get_by_label("検証実装に対応する実行結果")).to_contain_text("対応する実行記録は未確認")
                from sael.verification.regression_management import target_key
                target = dict(testRef="fixture", profileId=model.profile, seed=7, compileDigest="C", runOptionsDigest="O")
                key = target_key(target)
                scope = dict(snapshotId=model.snapshot_id, profileId=model.profile, runId="R1")
                plan = dict(id="B", revision=1, snapshotId=model.snapshot_id, profileRefs=[model.profile],
                            testRefs=["fixture"], seedPolicy={}, runnerPolicy={}, requiredTargets=[target])
                trial = dict(attemptId="A1", targetKey=key, runId="R1", start="2026-01-01T00:00:00Z",
                             executionStatus="completed", exitCode=1, diagnostics=[])
                batch = dict(plan=plan, attempts=[trial], requiredCheckpointIds={key: ["VP-FIFO-002-01/CP-01"]})
                results = [dict(patternId="VP-FIFO-002-01", checkpointId=cp, status=status)
                           for cp, status in [("CP-01", "pass"), ("CP-02", "fail")]]
                data = dict(kind="regression-management-candidate", snapshotId=model.snapshot_id, batches=[batch],
                            manifests=[dict(scope, **target, revision=1, compileOk=True, logRef="ART-FIXTURE-LOG", toolVersion="fixture-v1")],
                            evidenceRuns=[dict(scope, provenance="simulation", results=results)])
                (project / "analysis/regression-management.json").write_text(json.dumps(data), encoding="utf-8")
                review.get_by_role("button", name="対応する実行結果を確認").click()
                linked = review.get_by_label("検証実装に対応する実行結果")
                expect(linked).to_contain_text("チェックポイント pass")
                expect(linked).to_contain_text("実行全体の判定 fail")
                linked.get_by_text("実行条件と証跡").click()
                expect(linked).to_contain_text("fixture-v1")
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    out = Path("evidence/browser/verification-linked-run")
                    out.mkdir(parents=True, exist_ok=True)
                    for theme in ("light", "dark"):
                        page.evaluate("(light)=>document.body.classList.toggle('light',light)", theme == "light")
                        linked.screenshot(path=str(out / (theme + ".png")))
                linked.get_by_role("button", name="登録ログを開く").click()
                expect(page.locator("body")).to_contain_text("fixture checkpoint failure")
                page.get_by_role("button", name="検証実装の比較に戻る").click()
                expect(linked).to_contain_text("fixture-v1")
                roles.get_by_role("row").filter(has_text="MONITOR").get_by_role("button", name="関連を確認").click()
                roles.get_by_role("button", name="TR-Z-MONITOR-050", exact=False).click()
                expect(review).to_contain_text("CP-01 · MONITOR · 50 / 51")
                expect(review).to_contain_text("期待値未確定")
                review.get_by_label("確認項目", exact=True).select_option("oracle")
                expect(review.locator('option[value="MATCH"]')).to_be_disabled()
                review.get_by_label("確認項目", exact=True).select_option("sample_phase")
                expect(review.locator('option[value="MATCH"]')).to_be_enabled()
                review.get_by_label("判断の根拠").fill("sampling phase を確認中")
                review.get_by_role("button", name="次の実装").click()
                expect(review).to_contain_text("CP-01 · MONITOR · 51 / 51")
                expect(review.get_by_role("button", name="前の実装")).to_be_focused()
                page.keyboard.press("Enter")
                expect(review).to_contain_text("CP-01 · MONITOR · 50 / 51")
                expect(review.get_by_label("確認項目", exact=True)).to_have_value("sample_phase")
                expect(review.get_by_label("判断の根拠")).to_have_value("sampling phase を確認中")
                roles.get_by_role("row").filter(has_text="DRIVER").get_by_role("button", name="関連を確認").click()
                roles.get_by_role("button", name="TR-CP-002-01-CP-01", exact=False).click()
                expect(review).to_contain_text("CP-01 · DRIVER · 1 / 2")
                review.get_by_role("button", name="次の実装").click()
                expect(review).to_contain_text("CP-01 · DRIVER · 2 / 2")
                expect(review.get_by_role("button", name="次の実装")).to_be_disabled()
                review.get_by_role("button", name="前の実装").click()
                expect(review).to_contain_text("CP-01 · DRIVER · 1 / 2")
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    out = Path("evidence/browser/verification-role-links")
                    out.mkdir(parents=True, exist_ok=True)
                    for theme in ("light", "dark"):
                        page.evaluate("(light)=>document.body.classList.toggle('light',light)", theme == "light")
                        roles.screenshot(path=str(out / (theme + ".png")))
                roles.get_by_role("row").filter(has_text="SEQUENCE").get_by_role("button", name="関連を確認").click()
                roles.get_by_role("button", name="TR-SEQ", exact=False).click()
                expect(review).to_contain_text("TR-SEQ · 意味レビュー")
                review.get_by_label("確認項目", exact=True).select_option("stimulus")
                review.get_by_role("button", name="選択範囲の静的UVM根拠").click()
                facts = review.get_by_label("計画の確認根拠")
                expect(facts).to_contain_text("start_item(req)", timeout=15000)
                expect(facts).to_contain_text("finish_item(req)")
                review.get_by_role("button", name="次の構文候補").click()
                expect(facts).to_contain_text("start_item(last_req)")
                expect(facts).not_to_contain_text("finish_item(req)")
                review.get_by_role("button", name="前の構文候補").click()
                expect(facts).to_contain_text("finish_item(req)")
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    out = Path("evidence/browser/verification-uvm-aspects")
                    out.mkdir(parents=True, exist_ok=True)
                    for theme in ("light", "dark"):
                        page.evaluate("(light)=>document.body.classList.toggle('light',light)", theme == "light")
                        facts.screenshot(path=str(out / (theme + ".png")))
                dialog.get_by_role("button", name="意味レビュー").first.click()
                try:
                    expect(dialog.locator("[data-review]")).to_contain_text("関連レビュー", timeout=15000)
                except AssertionError:
                    print("REVIEW STATUS", ascii(dialog.locator("[data-review]").inner_text()))
                    raise
                expect(dialog.get_by_role("button", name="判断を保存")).to_be_disabled()
                expect(dialog.locator("[data-review]")).to_contain_text("観測対象")
                expect(dialog.locator("[data-review] pre")).not_to_have_text("取得中…", timeout=15000)
                expect(dialog.locator("[data-review] pre")).not_to_contain_text("取得できません")
                anchor = dialog.locator("[data-rows]").get_by_role("button", name="ANC-SVA-A-EMPTY-REJECT", exact=False)
                expect(anchor).to_be_visible()
                anchor.locator("xpath=ancestor::article").get_by_role("button", name="意味レビュー").click()
                inspect = dialog.get_by_role("button", name="選択範囲の静的SVA根拠")
                expect(inspect).to_be_enabled(timeout=15000)
                inspect.click()
                choose = dialog.locator("[data-sva-choice]").first
                expect(choose).to_be_attached(timeout=30000)
                choose.locator("xpath=ancestor::details").locator("summary").click()
                choose.click()
                dialog.get_by_label("確認項目").select_option("vacuity")
                expect(dialog.get_by_label("計画の確認根拠")).to_contain_text("構文から判断できません")
                expect(dialog.get_by_label("計画の確認根拠")).to_contain_text("空成功 100")
                expect(dialog.get_by_label("計画の確認根拠")).to_contain_text("非空成功なし")
                expect(dialog.get_by_label("計画の確認根拠")).to_contain_text("Run FIXTURE-EMPTY")
                dialog.get_by_label("前件成立レポート").select_option("ART-FIXTURE-HITS")
                dialog.get_by_role("button", name="前件成立回数を照合").click()
                expect(dialog.get_by_label("計画の確認根拠")).to_contain_text("前件成立 0 回 · 同名候補")
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    out = Path("evidence/browser/verification-sva-vacuity")
                    out.mkdir(parents=True, exist_ok=True)
                    for theme in ("light", "dark"):
                        page.evaluate("(light)=>document.body.classList.toggle('light',light)", theme == "light")
                        dialog.screenshot(path=str(out / (theme + ".png")))
                anchor.click()
                expect(dialog).not_to_be_visible()
                resume = page.get_by_role("button", name="検証実装の比較に戻る")
                expect(resume).to_be_visible()
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    out = Path("evidence/browser/verification-source-return")
                    out.mkdir(parents=True, exist_ok=True)
                    for theme in ("light", "dark"):
                        page.evaluate("(light)=>document.body.classList.toggle('light',light)", theme == "light")
                        page.screenshot(path=str(out / (theme + ".png")))
                resume.click()
                expect(anchor).to_be_focused()
                expect(dialog.get_by_label("確認項目", exact=True)).to_have_value("vacuity")
                expect(dialog.get_by_label("計画の確認根拠")).to_contain_text("前件成立 0 回")
                expect(filters).to_have_value("missing")
                expect(resume).to_be_hidden()
                review.get_by_label("判断の根拠").fill("再読み込み後の下書き")
                page.reload()
                expect(page.locator("#verification-sources-open")).to_be_attached(timeout=30000)
                # Open the review and select the same trace and aspect.
                button = page.locator("#verification-sources-open")
                for menu in button.locator("xpath=ancestor::details").all():
                    if not menu.evaluate("e => e.open"):
                        menu.locator("summary").first.click()
                button.click()
                dialog.locator("[data-pattern]").fill("VP-FIFO-002-01")
                dialog.get_by_role("button", name="表示", exact=True).click()
                dialog.locator("[data-rows]").get_by_role("button", name="意味レビュー").first.click()
                expect(review.get_by_label("確認項目", exact=True)).to_be_visible()
                review.get_by_label("確認項目", exact=True).select_option("vacuity")
                expect(review.get_by_label("判断の根拠")).to_have_value("再読み込み後の下書き")
                page.evaluate("""() => {
                  const original=Storage.prototype.setItem
                  Storage.prototype.setItem=function(key,value){
                    if(key.startsWith('sael:verification-drafts:'))throw new DOMException('quota','QuotaExceededError')
                    return original.call(this,key,value)
                  }
                }""")
                review.get_by_label("判断の根拠").fill("容量超過時の入力")
                expect(dialog).to_contain_text("セッション保存に失敗")
                expect(review.get_by_label("判断の根拠")).to_have_value("容量超過時の入力")
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
