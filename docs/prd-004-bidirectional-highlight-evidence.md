# PRD-004 双方向ハイライト 試験証跡（#55）

この文書は試験の記録であり、仕様の正本ではない。

## 対象

- 対象要求: PRD-004（仕様とRTLの左右表示・双方向の精密ハイライト）
- 関連受入: AT-001, AT-002, AT-004, AT-006, AT-007
- 監査時HEAD: 8ed81e3
- 作業開始時HEAD: 01c9379b
- 変更コミット: この文書を含むコミット（コミット自身のハッシュはコミットメッセージに記載）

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

## 再現手順

試験fixtureは `examples/sync_fifo` を一時ディレクトリへコピーして作る。RTL・仕様原文は変更しない。PRD-004試験では `.sael/anchors/ANC-SPEC-005.json` の範囲を74–75行に広げ、`textHash` を範囲の文字列から再計算する（一時コピーのみ）。

```
python tests/browser_bidirectional_highlight.py
python tests/browser_acceptance_compare.py --case AT-006
python tests/viewer_selection_burst.py
node tests/workbench_selection_reverse_browser.cjs
```

## 結果

| 試験 | コマンド | 結果 |
|---|---|---|
| PRD-004 双方向（複数行仕様・同一fixture） | `python tests/browser_bidirectional_highlight.py` | 合格（終了コード0） |
| AT-006 Follow | `python tests/browser_acceptance_compare.py --case AT-006` | 合格 |
| AT-007 逆順解放・収束 | `python tests/viewer_selection_burst.py` | 合格（終了コード0） |
| AT-007 node版 | `node tests/workbench_selection_reverse_browser.cjs` | 未達: `Cannot find module 'playwright'`（MODULE_NOT_FOUND）で起動できず |

AT-007の収束検査では、逆順解放の直後に接続警告（`connection-warning`）と再試行ボタンのDOM変更が数件出た。その後、要求数とDOM変更数は変化しなくなり、収束した。警告の表示が保留応答の時間に起因するかは未確認。

## 未達・制限

- Windows実ズームでの確認: 未実施。
- 独立レビュー（別の作業者による確認）: 未実施。
- 別OSでの実行: 未実施。
- 実データ（examples/sync_fifo の仕様アンカーは全て1行）での複数行仕様の確認: 未達。複数行は一時fixtureで作った。
- AT-007 node版（`tests/workbench_selection_reverse_browser.cjs`）: 依存モジュール未導入のため未実行。
