from viewer_helpers import enable_follow, show_candidate
from playwright.sync_api import expect, sync_playwright
import os
import sys
from pathlib import Path
from threading import Thread
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import serve

class TestHTTPServer(serve.ThreadingHTTPServer):
    def __exit__(self,*args):
        self.shutdown()
        thread=getattr(self,"test_thread",None)
        if thread:thread.join()
        return super().__exit__(*args)

if __name__ == "__main__":
    with sync_playwright() as pw, TestHTTPServer(("127.0.0.1",0),serve.Handler) as server:
        server.project=serve.PROJECT
        server.state=serve.State(server)
        server.state.refresh()
        server_thread=Thread(target=server.serve_forever,daemon=True)
        server.test_thread=server_thread
        server_thread.start()
        browser = pw.chromium.launch(channel="msedge",headless=True)
        page = browser.new_page(viewport={"width":1440,"height":860})
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.set_default_timeout(3000)
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        def click(css):
            target=page.locator(css).first
            if not target.is_visible():
                menu=target.locator("xpath=ancestor::details[1]")
                if menu.count() and not menu.evaluate("el=>el.open"):
                    menu.locator("summary").click()
            target.click()
        page.wait_for_selector("#spec .raw")
        split = page.locator("main>input[type=range]")
        initial_split=int(split.input_value())
        split.focus()
        split.press("ArrowRight")
        changed_split=split.input_value()
        assert int(changed_split)>initial_split
        page.reload()
        page.wait_for_selector("#spec .raw")
        assert page.locator("main>input[type=range]").input_value() == changed_split
        click("#ai-open")
        page.wait_for_selector("#task-dialog[open]")
        click("#task-dialog [data-plan]")
        page.locator("#task-dialog [data-summary]").filter(has_text="実行できる割当がありません").wait_for()
        assert "adapter未登録" not in page.locator("#task-dialog").inner_text()
        click("#task-dialog [data-close]")
        assert not page.locator("#rtl mark").count()
        click("#source")
        click("#spec [data-id=REQ-FIFO-003]")
        expect(page.locator("#links button[data-id]")).to_have_count(4)
        assert "子要求経由 3" in page.locator("#links").inner_text()
        click("#aux-toggle")
        interface=page.locator("#interface details")
        expect(interface).to_have_count(1)
        assert "一致 · 11端子" in interface.inner_text()
        interface.locator("summary").click()
        assert "wr_data" in interface.inner_text()
        click("#spec [data-id=REQ-FIFO-003-A]")
        expect(page.locator("#interface")).to_contain_text("上位要求 REQ-FIFO-003 からの割当候補")
        enable_follow(page)
        show_candidate(page)
        print(errors,page.locator("#rtl mark").all_text_contents())
        assert "wr_accept" in page.locator("#rtl mark").first.inner_text()
        assert page.locator("#rtl").bounding_box()["width"]>400
        page.screenshot(path=os.path.join(os.environ["TEMP"],"sael-dark.png"))
        click("#source")
        page.wait_for_selector("#spec .raw")
        # Follow centering scrolls #spec asynchronously; let it settle before sampling.
        page.locator("#spec").evaluate("""el=>new Promise(resolve=>{
            let last=-1,stable=0
            const tick=()=>{stable=el.scrollTop===last?stable+1:0;last=el.scrollTop
                stable>=10?resolve():requestAnimationFrame(tick)}
            tick()})""")
        left_scroll=page.locator("#spec").evaluate("el=>el.scrollTop")
        assert left_scroll>0
        page.locator("#right-kind").select_option("pattern")
        assert page.locator("#spec").evaluate("el=>el.scrollTop")==left_scroll
        assert page.locator("#verification article").count()>0
        click("#verification [data-id=VP-FIFO-003-03]")
        expect(page.locator("#verification .pattern-card.active")).to_have_attribute("data-id","VP-FIFO-003-03")
        click("#verification .pattern-card.active [data-checkpoint=CP-04]")
        expect(page.locator("#verification [data-checkpoint=CP-04][aria-pressed=true]")).to_have_count(1)
        click('#verification [data-observed-checkpoint="CP-04"] [data-id^=ANC-SVA]')
        assert page.locator("#right-kind").input_value()=="sva"
        click("#pattern-back")
        assert page.locator("#right-kind").input_value()=="pattern"
        expect(page.locator("#verification [data-checkpoint=CP-04][aria-pressed=true]")).to_have_count(1)
        page.locator("#right-kind").select_option("sva")
        assert page.locator("#verification .row").count()>0
        page.locator("#right-kind").select_option("rtl")
        click("#source")
        show_candidate(page)
        click("#pin")
        click("#spec [data-id=REQ-FIFO-003-B]")
        assert "wr_accept" in page.locator("#rtl mark").first.inner_text()
        click("#swap")
        assert page.locator("#rtl").bounding_box()["x"] < page.locator("#spec").bounding_box()["x"]
        click("#back")
        assert page.locator("#rtl").bounding_box()["x"] > page.locator("#spec").bounding_box()["x"]
        assert "wr_accept" in page.locator("#rtl mark").first.inner_text()
        right_scroll=page.locator("#rtl").evaluate("el=>el.scrollTop")
        page.evaluate("window.getSelection().removeAllRanges()")
        click("#rtl mark")
        page.wait_for_selector("#status [data-id=REQ-FIFO-005]")
        click("#status [data-id=REQ-FIFO-005]")
        page.wait_for_function("id=>document.querySelector('#jump').value===id",arg="REQ-FIFO-005")
        assert page.locator("#rtl").evaluate("el=>el.scrollTop")==right_scroll
        click("#source")
        click("#spec [data-id=REQ-FIFO-003-A]")
        click("#pin")
        page.locator("#right-kind").select_option("sva")
        show_candidate(page)
        click("#verification .mapped")
        expect(page.locator('#status button[data-id^="REQ-FIFO-"]').first).to_be_visible()
        if not page.locator("#spec mark").count():
            click("#source")
        click("#theme")
        page.screenshot(path=os.path.join(os.environ["TEMP"],"sael-light.png"))
        assert page.locator("#spec mark").count()
        click("#matrix-open")
        page.wait_for_selector("#matrix tbody tr")
        assert page.locator("#matrix tbody tr").count()==32
        expect(page.locator("#matrix .mx-coverage")).to_contain_text("計画充足")
        expect(page.locator("#matrix .mx-coverage")).to_contain_text("現行合格")
        click("#matrix tbody button")
        assert not page.locator("#matrix").is_visible()
        selected = page.locator("#jump").input_value()
        page.wait_for_function("id=>new URLSearchParams(location.hash.slice(1)).get('req')===id",arg=selected)
        click("#matrix-open")
        page.locator("#matrix input[type=search]").fill("REQ-FIFO-003-A")
        compare_row=page.locator("#matrix tbody tr").filter(has_text="REQ-FIFO-003-A").first
        compare_row.get_by_role("button",name="仕様とパタンを比較").click()
        assert not page.locator("#matrix").is_visible()
        assert page.locator("#right-kind").input_value()=="pattern"
        assert page.locator("#spec .raw").count()>0
        assert page.locator("#verification article").count()>0
        assert page.locator("#verification .pattern-card.active").count()==1
        assert page.locator("#verification [data-checkpoint][aria-pressed=true]").count()==1
        page.locator("#back").click()
        page.locator("#next").click()
        assert page.locator("#right-kind").input_value()=="pattern"
        assert page.locator("#verification [data-checkpoint][aria-pressed=true]").count()==1
        selected=page.locator("#jump").input_value()
        pattern_id=page.locator("#verification .pattern-card.active").get_attribute("data-id")
        checkpoint_id=page.locator("#verification [data-checkpoint][aria-pressed=true]").get_attribute("data-checkpoint")
        page.wait_for_function("id=>new URLSearchParams(location.hash.slice(1)).get('req')===id",arg=selected)
        page.wait_for_function("([p,c])=>{const q=new URLSearchParams(location.hash.slice(1));return q.get('pattern')===p&&q.get('checkpoint')===c}",arg=[pattern_id,checkpoint_id])
        assert "session" not in page.url and "examples" not in page.url
        page.reload()
        page.wait_for_selector("#jump option",state="attached")
        assert page.locator("#jump").input_value()==selected
        assert page.locator("#right-kind").input_value()=="pattern"
        assert page.locator("#verification .pattern-card.active").count()==1
        assert page.locator("#verification [data-checkpoint][aria-pressed=true]").count()==1

        # Fault-inject a missing verification obligation in the published model,
        # without changing the source fixture, to exercise the explicit gap view.
        model=server.state.versions[0]
        missing=next(item for item in model.by_kind["VerificationObligation"]
                     if item["requirementId"]!="REQ-FIFO-003-A")
        removed=[item for item in model.by_kind["VerificationObligation"]
                 if item["requirementId"]==missing["requirementId"]
                 and item["acceptanceId"]==missing["acceptanceId"]]
        for item in removed:model.records.pop(item["id"])
        model.by_kind["VerificationObligation"][:]=[
            item for item in model.by_kind["VerificationObligation"] if item not in removed]
        server.state.publish(model)
        page.reload()
        page.wait_for_selector("#spec .raw")
        click("#matrix-open")
        page.locator("#matrix select").select_option(label="義務未登録")
        gap_row=page.locator("#matrix tbody tr").first
        gap_row.get_by_role("button",name="仕様と不足を確認").click()
        expect(page.locator("#verification .matrix-gap")).to_contain_text("検証義務が登録されていません")
        page.locator("#back").click()
        page.locator("#next").click()
        expect(page.locator("#verification .matrix-gap")).to_be_visible()
        page.wait_for_function("()=>new URLSearchParams(location.hash.slice(1)).has('gap')")
        page.reload()
        page.wait_for_selector("#verification .matrix-gap")
        assert not errors, errors
        browser.close()
