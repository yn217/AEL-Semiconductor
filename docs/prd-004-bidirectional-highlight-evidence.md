# PRD-004 双方向ハイライト 試験証跡（#55）

この文書は試験の記録であり、仕様の正本ではない。

## 対象

- 対象要求: PRD-004（仕様とRTLの左右表示・双方向の精密ハイライト）
- 関連受入: AT-001, AT-002, AT-004, AT-006, AT-007
- 監査時HEAD: 8ed81e3
- 作業開始時HEAD: 01c9379b
- 試験実行時HEAD: eadc57c2（この文書の更新と AT-001 試験の変更を含むコミットの直前）。この文書を含むコミットのハッシュはそのコミットで `git log` により確認

## 環境

- OS: Windows 10 Home 10.0.19045
- Python: 3.10（Playwright for Python, `channel="msedge"`, headless）
- Node.js: v24.18.0（`playwright` npmモジュールは未導入）
- ブラウザ: Microsoft Edge（headless）
- 表示: 1600x1000（PRD-004試験）、1440x860（AT-006）

## 合格条件

1. 仕様アンカーが複数行（74–75行）の要求REQ-FIFO-005を、仕様側から選択したとき、仕様ペインに74・75行が選択表示され、RTL側の対応範囲も表示される。
2. RTLの複数行範囲（同じfixtureの関連範囲）から逆引きした要求REQ-FIFO-005について、仕様側の74・75行とRTL側の対応行が同じ検査で一致する。
3. AT-006: Follow OFFで左右の一方をスクロールしても、もう片方のスクロール位置は変わらない（両方向）。Follow ONへ戻してもスクロール同期は起きず、次の選択でRTL側の対応行が見える位置へ追従する。
4. AT-007: 100回連続選択し、保留した応答を全て逆順に解放しても、最後の選択以外の古い応答は描画されず、解放後に要求数とDOM変更が収束する。
5. AT-001（docs/05-acceptance.md:35）: 仕様原文のREQ-FIFO-003をクリックすると、正しいRTL式が表示され、範囲が正確に強調され、選択IDが一致する。
6. AT-002（docs/05-acceptance.md:36）: RTLのwr_ptr更新を選択すると、対応する全要求（REQ-FIFO-001、003-B、006）が表示され、選択すると仕様原文へ戻る。
7. AT-004（docs/05-acceptance.md:38）: RTL右タブを検証パタン/SVAへ切り替えても、左の仕様の選択とスクロールは変わらず、右の関連項目が一致する。

## 再現手順

試験fixtureは `examples/sync_fifo` を一時ディレクトリへコピーして作る。RTL・仕様原文は変更しない。PRD-004試験では `.sael/anchors/ANC-SPEC-005.json` の範囲を74–75行に広げ、`textHash` を範囲の文字列から再計算する（一時コピーのみ）。

```
python tests/browser_bidirectional_highlight.py
python tests/browser_multiline_spec_reverse.py
python tests/browser_acceptance_compare.py --case AT-006
python tests/viewer_selection_burst.py
python tests/browser_acceptance_compare.py --case AT-001
python tests/browser_acceptance_compare.py --case AT-002
python tests/browser_acceptance_compare.py --case AT-004
python -m unittest discover -s tests -p test_browse_http.py
node tests/workbench_selection_reverse_browser.cjs
```

## 結果

| 試験 | コマンド | 結果 |
|---|---|---|
| PRD-004 双方向（複数行仕様・同一fixture） | `python tests/browser_bidirectional_highlight.py` | 合格（終了コード0） |
| 元仕様の複数行（examples/async_fifo、REQ-AF-001/002/007の2行アンカー）→RTL、RTL→仕様を同一fixtureで検査 | `python tests/browser_multiline_spec_reverse.py` | 合格（"Multi-line spec / RTL reverse highlight: PASS"） |
| AT-001 原文REQ-FIFO-003クリック→RTL式完全一致・選択ID一致 | `python tests/browser_acceptance_compare.py --case AT-001` | 合格（"focused browser check passed"） |
| AT-002 wr_ptr→全要求・仕様へ戻る | `python tests/browser_acceptance_compare.py --case AT-002` | 合格（同上） |
| AT-004 右タブ切替で左不変 | `python tests/browser_acceptance_compare.py --case AT-004` | 合格（同上） |
| AT-006 Follow | `python tests/browser_acceptance_compare.py --case AT-006` | 合格 |
| 逆引き回帰（重複排除・フォールバック再構築） | `python -m unittest discover -s tests -p test_browse_http.py` | 未達: 55件中 failure 1件・error 2件。逆引き試験 `test_reverse_selection_deduplicates_across_anchor_pages` は成功。失敗3件はすべてRTLタスク計画の試験（後述） |
| AT-007 逆順解放・収束 | `python tests/viewer_selection_burst.py` | 合格（終了コード0） |
| AT-007 node版 | `node tests/workbench_selection_reverse_browser.cjs` | 未達: `Cannot find module 'playwright'`（MODULE_NOT_FOUND）で起動できず |

AT-007の収束検査では、逆順解放の直後に接続警告（`connection-warning`）と再試行ボタンのDOM変更が数件出た。その後、要求数とDOM変更数は変化しなくなり、収束した。警告の表示が保留応答の時間に起因するかは未確認。

## 未達・制限

- Windows実ズームでの確認: 未実施。
- 独立レビュー（別の作業者による確認）: 未実施。
- 別OSでの実行: 未実施。
- AT-007 node版（`tests/workbench_selection_reverse_browser.cjs`）: 依存モジュール未導入のため未実行。
- RTLタスク計画の試験3件（`test_rtl_summary_and_authenticated_range_page`、`test_rtl_task_plan_keeps_multiple_source_identity_for_cross_file_context`、`test_rtl_task_plan_api_is_snapshot_bound_and_omits_source_text`）: 未達。PRD-004の逆引きとは別機能である。
  - 契約 `contracts/api/openapi.json` の `RtlTaskPlan` に `requestBudget` が無く、実装は出力する。docs/ に `requestBudget` の定義はなく、契約変更は契約レビューを経るため、推測で変更していない。
  - 複数ファイルの試験は、`sv_indexes` の複製元 `ART-RTL` が索引キャッシュに無い（KeyError）。
  - 単一ファイルの試験は、ジョブ状態が `proposed` ではなく `incomplete_search` になる。判定規則は仕様で確定していないため、推測で変更していない。
- 仕様側の複数行範囲は、REQ-FIFO-005（examples/sync_fifo, ANC-SPEC-005 は1行）では一時fixtureで確認した。元仕様の複数行は examples/async_fifo の REQ-AF-001/002/007 で確認した（上記の表）。
- AT-001 の仕様側の強調（`#spec mark`）は、仕様原文からの選択では検査していない。仕様側の強調は未確定。
