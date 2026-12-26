"""Focused browser check of the standalone coverage resolution component."""
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    source = (ROOT / "viewer/features/coverage/coverage-resolution.mjs").read_text(encoding="utf8")
    fixture = r"""
    const api=async (mode,args)=>{
      if(mode==='residual')return {family:'COV-004',axis:'PROCESSED',denominatorState:'PROVISIONAL',fresh:true,
        originalDenominator:2,approved:0,excluded:0,remaining:2,filteredCount:1,nextOffset:null,
        items:[{id:'M1',states:{processing:'UNKNOWN'},refs:['REQ-1'],refCount:1}]}
      if(mode==='preview')return {targets:[{id:'M1',refs:['REQ-1']}],skipped:[]}
      if(mode==='groups')return {union:{members:1,met:0,approved:0,excluded:0},nextOffset:null,
        items:[{groupId:'G1',members:1,met:0,approved:0,excluded:0}]}
      if(mode==='history')return [{binding:'old',snapshotId:'old-id',family:'COV-004',axis:'PROCESSED',denominatorState:'FIXED'}]
      if(mode==='compare')return {counts:{added:1},items:[{id:'M1',change:'added',before:null,after:{}}],nextOffset:null}
    }
    mountCoverageResolution(document.querySelector('main'),{api,metricId:'metric',binding:'binding',
      downloadCsv:async()=>new Blob(['scope,member\n'],{type:'text/csv'})})
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(accept_downloads=True)
            page.set_content("<main></main>")
            page.add_script_tag(type="module", content=source + "\n" + fixture)
            expect(page.get_by_text("元分母 2", exact=False)).to_be_visible()
            page.get_by_role("checkbox", name="M1 を選択").check()
            page.get_by_role("button", name="再処理プレビュー (1/200)").click()
            expect(page.get_by_text("未実行", exact=False)).to_be_visible()
            with page.expect_download() as download:
                page.get_by_role("button", name="表示条件を CSV 出力").click()
            assert download.value.suggested_filename == "coverage-metric.csv"
            page.get_by_role("button", name="グループ集計").click()
            page.get_by_role("checkbox", name="G1 を集計対象にする").check()
            page.get_by_role("button", name="選択グループの集計を更新").click()
            expect(page.get_by_text("選択グループの ID union", exact=False)).to_be_visible()
            page.get_by_role("button", name="版を比較").click()
            page.get_by_role("button", name="選択版と比較").click()
            expect(page.get_by_text("記録差分", exact=False)).to_be_visible()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
