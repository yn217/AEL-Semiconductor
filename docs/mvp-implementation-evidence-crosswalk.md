# AEL MVP 実装・受入の進捗照合

確認基準 [`c972e0e`](https://github.com/yn217/AEL--Semiconductor/commit/c972e0ece1dcf96cc586eb6e1d5e7616c5cdde1a) ｜ [#13](https://github.com/yn217/AEL--Semiconductor/issues/13) ｜ [全仕様・担当Issue](specification-issue-map.md)

既存コード、試験参照、実行記録の静的照合。今回は試験を再実行していない。**製品実装、試験の存在、過去の限定実行、現行版の独立受入を分ける。** 実装率・受入合格率は未確定。

## 今回見直した進捗

- [#15](https://github.com/yn217/AEL--Semiconductor/issues/15)：[技術スパイク](38-technology-spike.md) に Windows 10 と WSL2 の起動・占有ポート拒否・再起動の3項目、SV・位置等23件の成功記録。Windowsの描画・実ズーム受入は別。
- [#22](https://github.com/yn217/AEL--Semiconductor/issues/22)：[Verilatorの故障対照ログ](../evidence/core/fifo-mutations.json) は正常24行、故障9種の検出。順序故障はCP-01が検出。この行動検査はSVA無効。別の[WSL2 SVA実行](36-fifo-simulation.md)は12パタン・32 checkpoint成功、14前件到達。独立oracle査読や現行版再現は残る。
- [#27](https://github.com/yn217/AEL--Semiconductor/issues/27)・[#28](https://github.com/yn217/AEL--Semiconductor/issues/28)：[旧版DEMOブラウザ記録](../evidence/browser/workbench-probe.json) には決定表のページング・絞込み・複数セル選択・候補RTLジャンプと、動作マトリクスの実操作がある。正式型・編集保存・全受入は別。
- 基本 AT/UIA 40件中39件は試験参照あり（未割当1件はM4）。M2追加36件のうち31件はM2適用候補。段階の正式決定や受入の代わりにしない。

## DEV 20件

| ID | タスク | 担当 | 照合した段階 | 根拠 | 次に確認すること |
|---|---|---|---|---|---|
| DEV-001 | 技術選定スパイク | [#15](https://github.com/yn217/AEL--Semiconductor/issues/15) | 両OSの限定試験記録あり | [技術スパイク](38-technology-spike.md) | 現行版の再実行・独立確認、配布ライセンス。Windows描画受入は別 |
| DEV-002 | 画面シェルとデザイントークン | [#1](https://github.com/yn217/AEL--Semiconductor/issues/1) | 製品UI・限定試験 | PR #3/#8/#12 | 実ズームと初見の設計者の操作 |
| DEV-003 | FIFO仕様・RTL・パタンfixture | [#22](https://github.com/yn217/AEL--Semiconductor/issues/22) | 実RTL/SVA・故障対照の記録 | [シミュレーション](36-fifo-simulation.md)、[故障ログ](../evidence/core/fifo-mutations.json) | 独立査読と現行版再現。SVAと行動検査は別 |
| DEV-004 | タブ・選択・履歴状態管理 | [#17](https://github.com/yn217/AEL--Semiconductor/issues/17) | 製品状態管理・限定試験 | PR #4/#6/#8/#10/#11 | 100操作＋逆順応答と履歴、関連線 |
| DEV-005 | Markdown/RTL比較表示 | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) | 製品比較・限定試験 | PR #5/#7/#12 | REQ-FIFO-003の複数範囲と逆引き |
| DEV-006 | 検証パタン表/詳細・SVA比較 | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) | 製品比較・限定試験 | PR #8/#9/#10 | checker/SVA全範囲と欠落・旧版 |
| DEV-007 | schemaとmodel loader | [#18](https://github.com/yn217/AEL--Semiconductor/issues/18) | 製品型・読み込みコード | [model_loader.py](../model_loader.py) | 正常・異常を版付きで受入 |
| DEV-008 | Markdown source map | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) | 製品位置変換・限定試験 | PR #7 | 長行・Windows・再索引 |
| DEV-009 | SV source adapter | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) | 製品SV抽出・両OS限定試験 | [技術スパイク](38-technology-spike.md) | マクロと構文制約の独立確認 |
| DEV-010 | resolver・index | [#20](https://github.com/yn217/AEL--Semiconductor/issues/20) | 製品resolver・索引あり | [resolver.py](../resolver.py) | 版、曖昧、欠損、逆引き |
| DEV-011 | CLI・rule engine | [#21](https://github.com/yn217/AEL--Semiconductor/issues/21) | 製品CLIあり | [sael.py](../sael.py) | 同一入力の2回比較とオフラインログ |
| DEV-012 | snapshot API | [#20](https://github.com/yn217/AEL--Semiconductor/issues/20) | 製品APIあり | [browse.py](../browse.py) | 取消・版公開・競合を実APIで受入 |
| DEV-013 | Workbench実API接続 | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) | 製品API接続・限定試験 | PR #9/#12 | 各比較経路を同じ対象版で再実行 |
| DEV-014 | matrix・検証計画 | [#23](https://github.com/yn217/AEL--Semiconductor/issues/23) | 製品マトリクスあり | [viewer/matrix.js](../viewer/features/trace-graph/matrix.js) | 不足・NA・未決・空分母の混在 |
| DEV-015 | レビュー・リンク提案 | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) | 製品レビュー・画面証拠 | [レビュー取得](../evidence/browser/review-capture.json) | 承認・拒否・競合をHTTPとUIで照合 |
| DEV-016 | 証跡manifest取り込み | [#24](https://github.com/yn217/AEL--Semiconductor/issues/24) | 製品取り込み・実行記録 | [実RTL/SVA](36-fifo-simulation.md)、[証跡画面](../evidence/browser/evidence-pane-probe.json) | DEMO/旧版/実FAIL/未実行を混在させる |
| DEV-017 | 安全・性能・UI回帰 | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) | 限定UI・性能測定 | [性能記録](../evidence/browser/README.md)、PR #3/#7/#12 | 実ズーム、初見、承認リンク経路の性能 |
| DEV-018 | 導入ガイド | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) | 導入文書と起動記録 | [導入](32-installation-and-operations.md)、[技術スパイク](38-technology-spike.md) | 新規・既存案件、配布依存の再現 |
| DEV-019 | 組合せ検証・決定表 | [#27](https://github.com/yn217/AEL--Semiconductor/issues/27) | 閲覧実装・候補評価 | [プレビュー](decision-combination-preview.md) | 軸/規則編集・保存・正式型と独立oracle |
| DEV-020 | 動作組合せ・時系列ビュー | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) | 閲覧実装・候補評価 | [プレビュー](decision-combination-preview.md) | 動作/時系列編集、探索再開・Gap承認と保存 |

## MUST 16件

[要求定義](01-product-requirements.md) と [既存の確認表](37-mvp-readiness.md) の対応。コード・試験の存在だけで適合とは判定しない。

| ID | 要求 | 実装箇所 | 試験参照 | 担当 |
|---|---|---|---|---|
| PRD-001 | 既存Markdown仕様の節・段落・表行を参照し、原文をそのまま表示 | `source_index.py`、`viewer/markdown-line.js` | [test_source_range.py](../tests/test_source_range.py)、[viewer_markdown.py](../tests/viewer_markdown.py) | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) |
| PRD-002 | 仕様項目を安定ID・版・適用範囲・責任者・状態付きで管理 | `schemas/record.schema.json`、`model_loader.py` | [test_model_cli.py](../tests/test_model_cli.py)、[viewer_manual_requirement.py](../tests/viewer_manual_requirement.py) | [#18](https://github.com/yn217/AEL--Semiconductor/issues/18) |
| PRD-003 | 仕様、RTL、検証パタン、SVA、カバレッジ定義、実行結果を多対多でリンク | `browse.py`、`resolver.py` | [test_resolver.py](../tests/test_resolver.py)、[viewer_impact.py](../tests/viewer_impact.py) | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) |
| PRD-004 | Workbenchで左右同時表示し、仕様・コード両方向の選択で対応範囲をハイライト | `viewer/app.js`、`viewer/link-overlay.js` | [viewer_smoke.py](../tests/viewer_smoke.py)、[viewer_link_overlay.py](../tests/viewer_link_overlay.py) | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) |
| PRD-005 | 1要求が複数ファイル・複数非連続範囲に対応する場合にすべて閲覧可能 | `browse.py`、`viewer/artifact-tabs.js` | [test_compact_impact.py](../tests/test_compact_impact.py)、[viewer_artifact_tabs.py](../tests/viewer_artifact_tabs.py) | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) |
| PRD-006 | 実装箇所の関係の種類（受付、状態更新、出力、禁止条件など）と理由を表示 | `viewer/review.js`、`viewer/app.js` | [viewer_link_overlay.py](../tests/viewer_link_overlay.py) | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) |
| PRD-007 | 構文アンカーを使用し、行挿入による行番号変化に追随。曖昧時は停止 | `sv_adapter.py`、`resolver.py` | [test_sv_adapter.py](../tests/test_sv_adapter.py)、[test_resolver.py](../tests/test_resolver.py) | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) |
| PRD-008 | リンク未登録、候補、承認済み、変更後要レビュー、欠損を区別 | `model_loader.py`、`reviews.py` | [test_reviews.py](../tests/test_reviews.py)、[viewer_review.py](../tests/viewer_review.py) | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) |
| PRD-009 | リンク有無、実装確認、実行結果、機能カバレッジを別の状態として表示 | `coverage_report.py`、`evidence.py`、`viewer/matrix.js` | [test_evidence.py](../tests/test_evidence.py)、[viewer_functional_coverage.py](../tests/viewer_functional_coverage.py) | [#24](https://github.com/yn217/AEL--Semiconductor/issues/24) |
| PRD-010 | リビジョン、コンフィグ、テスト実行日時、ツール、証跡出所を記録 | `evidence.py`、EvidenceRun スキーマ | [test_evidence.py](../tests/test_evidence.py) | [#24](https://github.com/yn217/AEL--Semiconductor/issues/24) |
| PRD-011 | 仕様/RTL/検証変更の影響範囲と関連リンクの陳腐化を検出 | `browse.py`、`source_diff.py`、`model_loader.py` | [test_change_impact.py](../tests/test_change_impact.py)、[test_verified_load.py](../tests/test_verified_load.py)、[test_three_kind_change_impact.py](../tests/test_three_kind_change_impact.py) | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25)、[#62](https://github.com/yn217/AEL--Semiconductor/issues/62) |
| PRD-012 | オフラインのCLI/CIで決定論的チェック。LLMなしで再現可能 | `sael.py`、`model_loader.py` | [test_model_cli.py](../tests/test_model_cli.py) | [#21](https://github.com/yn217/AEL--Semiconductor/issues/21) |
| PRD-013 | 未リンク要求、未実施、失敗、対象外、証跡不足を表形式で検索・絞込み | `coverage_report.py`、`viewer/matrix.js` | [test_matrix_index.py](../tests/test_matrix_index.py)、[viewer_matrix_coverage.py](../tests/viewer_matrix_coverage.py) | [#23](https://github.com/yn217/AEL--Semiconductor/issues/23) |
| PRD-014 | 設計変更とリンク変更を差分としてレビュー可能、AIによる無断承認を禁止 | `reviews.py`、`viewer/source-diff.js` | [test_reviews.py](../tests/test_reviews.py)、[viewer_pattern_diff.py](../tests/viewer_pattern_diff.py) | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) |
| PRD-015 | ローカルで動作し、外部へのRTL・仕様送信をデフォルト無効 | `serve.py`、`providers.py` | [test_browse_http.py](../tests/test_browse_http.py)、[test_providers.py](../tests/test_providers.py) | [#15](https://github.com/yn217/AEL--Semiconductor/issues/15) |
| PRD-024 | RTL等の既存ファイルを強制変更せずに導入できる | `project_init.py`、`spec_import.py` | [test_init.py](../tests/test_init.py)、[test_spec_import.py](../tests/test_spec_import.py) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30)、[#67](https://github.com/yn217/AEL--Semiconductor/issues/67) |

## 基本受入40件

正本: [05](05-acceptance.md)、[07](07-workbench-interaction-detail.md)。再実行方法: [受入監査](35-acceptance-audit.md)。

| ID | 段階 | 担当 | 既存試験参照 | 追加確認 |
|---|---|---|---|---|
| AT-001 | MVP | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) | [viewer_smoke.py](../tests/viewer_smoke.py)、[viewer_artifact_tabs.py](../tests/viewer_artifact_tabs.py) | PR #5/#7はFIFO-001の関連線・位置。FIFO-003の全条件は別。 |
| AT-002 | MVP | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) | [viewer_keyboard.py](../tests/viewer_keyboard.py)、[test_browse_http.py](../tests/test_browse_http.py) | 受入条件全体への適合は独立確認が必要 |
| AT-003 | MVP | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) | [viewer_smoke.py](../tests/viewer_smoke.py)、[test_matrix_index.py](../tests/test_matrix_index.py) | 受入条件全体への適合は独立確認が必要 |
| AT-004 | MVP | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) | [viewer_smoke.py](../tests/viewer_smoke.py) | PR #8/#12は要求、CP、RTLの選択維持。SVA全経路は別。 |
| AT-005 | MVP | [#24](https://github.com/yn217/AEL--Semiconductor/issues/24) | [viewer_smoke.py](../tests/viewer_smoke.py)、[test_checkpoint_task.py](../tests/test_checkpoint_task.py) | PR #9/#10は未紐付け・未実行・CP復元。全観測種別は別。 |
| AT-006 | MVP | [#17](https://github.com/yn217/AEL--Semiconductor/issues/17) | [viewer_smoke.py](../tests/viewer_smoke.py)、[viewer_selection_burst.py](../tests/viewer_selection_burst.py) | 旧版ブラウザ記録にFollow切替・独立スクロールあり。現行版で再確認。 |
| AT-007 | MVP | [#17](https://github.com/yn217/AEL--Semiconductor/issues/17) | [viewer_selection_burst.py](../tests/viewer_selection_burst.py) | PR #6/#11はページ応答順制御。既存の100操作試験は一定遅延で、厳密な逆順制御なし。 |
| AT-008 | MVP | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) | [test_resolver.py](../tests/test_resolver.py)、[test_sv_adapter.py](../tests/test_sv_adapter.py) | 受入条件全体への適合は独立確認が必要 |
| AT-009 | MVP | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) | [test_sv_adapter.py](../tests/test_sv_adapter.py)、[test_reviews.py](../tests/test_reviews.py) | 受入条件全体への適合は独立確認が必要 |
| AT-010 | MVP | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) | [test_resolver.py](../tests/test_resolver.py)、[test_sv_unit_stream.py](../tests/test_sv_unit_stream.py) | 受入条件全体への適合は独立確認が必要 |
| AT-011 | MVP | [#21](https://github.com/yn217/AEL--Semiconductor/issues/21) | [test_model_cli.py](../tests/test_model_cli.py)、[test_offline_diagnostics_matrix.py](../tests/test_offline_diagnostics_matrix.py) | CLIとマトリクスを同じ未リンク入力で突合。#142でRTLリンク・パターンリンクの削除をTRC-001とマトリクスの「RTL 不足」「パターン未リンク」で照合。 |
| AT-012 | MVP | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) | [test_reviews.py](../tests/test_reviews.py)、[viewer_smoke.py](../tests/viewer_smoke.py)、[test_review_candidate_conflict_http.py](../tests/test_review_candidate_conflict_http.py) | #146でAI候補だけのリンクが実装件数とcoverage CLIに入らず、承認後にだけ入ることを確認。受入条件全体への適合は独立確認が必要 |
| AT-013 | MVP | [#18](https://github.com/yn217/AEL--Semiconductor/issues/18) | [test_model_cli.py](../tests/test_model_cli.py) | 受入条件全体への適合は独立確認が必要 |
| AT-014 | MVP | [#24](https://github.com/yn217/AEL--Semiconductor/issues/24) | [test_evidence.py](../tests/test_evidence.py) | 現行FAIL・未実行・旧版PASSの混在を確認。not_run単発とは別。 |
| AT-015 | MVP | [#24](https://github.com/yn217/AEL--Semiconductor/issues/24) | [test_evidence.py](../tests/test_evidence.py) | 受入条件全体への適合は独立確認が必要 |
| AT-016 | MVP | [#24](https://github.com/yn217/AEL--Semiconductor/issues/24) | [test_evidence.py](../tests/test_evidence.py) | 受入条件全体への適合は独立確認が必要 |
| AT-017 | MVP | [#18](https://github.com/yn217/AEL--Semiconductor/issues/18) | [test_model_cli.py](../tests/test_model_cli.py) | 受入条件全体への適合は独立確認が必要 |
| AT-018 | MVP | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) | [test_reviews.py](../tests/test_reviews.py)、[viewer_review.py](../tests/viewer_review.py)、[test_review_candidate_conflict_http.py](../tests/test_review_candidate_conflict_http.py) | 旧版409と無断上書きなしを、同一のHTTP・画面証拠で照合。#146でHTTP側（旧snapshot・旧digest・既存候補の上書き・承認後の旧版却下）を確認。画面表示は未照合。 |
| AT-019 | MVP | [#17](https://github.com/yn217/AEL--Semiconductor/issues/17) | [viewer_smoke.py](../tests/viewer_smoke.py)、[viewer_source_search.py](../tests/viewer_source_search.py)、[browser_search_matrix_history.py](../tests/browser_search_matrix_history.py) | Edgeで検索→マトリクス→比較→戻る/進むを実行。要求、比較種別、仕様タブ、profileの保持を確認。独立承認は未実施。 |
| AT-020 | MVP | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) | [test_source_preview.py](../tests/test_source_preview.py)、[test_init.py](../tests/test_init.py) | 受入条件全体への適合は独立確認が必要 |
| AT-021 | MVP | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) | [test_source_range.py](../tests/test_source_range.py)、[test_source_columns.py](../tests/test_source_columns.py)、[test_source_search.py](../tests/test_source_search.py)、[viewer_markdown.py](../tests/viewer_markdown.py)、[browser_long_line_unicode.py](../tests/browser_long_line_unicode.py) | Windows Edgeで日本語・絵文字・CRLFを含む長行の関連列、列表示、左右交換後の保持を確認。独立承認は未実施。 |
| AT-022 | MVP | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) | [viewer_layout.py](../tests/viewer_layout.py)、[viewer_zoom.py](../tests/viewer_zoom.py)、[viewer_narrow.py](../tests/viewer_narrow.py)、[test_theme_contrast.py](../tests/test_theme_contrast.py) | Edgeの3ウィンドウサイズで100/125/150%と両テーマを確認。短い画面では原文ペインの高さを確保し、ページをスクロール可能にした。視認性の独立承認は未実施。 |
| AT-023 | MVP | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) | [viewer_keyboard.py](../tests/viewer_keyboard.py)、[browser_keyboard_traversal.py](../tests/browser_keyboard_traversal.py) | EdgeでTabとEnter/Spaceによる仕様一覧→RTL関連行→関連要求→履歴復帰を確認。フォーカスの輪郭と表示位置も検査。独立した受入承認は未実施。 |
| AT-024 | MVP | [#20](https://github.com/yn217/AEL--Semiconductor/issues/20) | [test_index_jobs.py](../tests/test_index_jobs.py)、[viewer_index_cancel.py](../tests/viewer_index_cancel.py) | 中断・失敗・削除の各条件で旧版保持を確認。 |
| AT-025 | MVP | [#21](https://github.com/yn217/AEL--Semiconductor/issues/21) | [test_model_cli.py](../tests/test_model_cli.py)、[test_offline_diagnostics_matrix.py](../tests/test_offline_diagnostics_matrix.py) | #142で外部接続を拒否したCLI checkを2回実行し、出力・診断順・exitの一致を確認。受入条件全体への適合は独立確認が必要 |
| AT-026 | MVP | [#23](https://github.com/yn217/AEL--Semiconductor/issues/23) | [test_matrix_index.py](../tests/test_matrix_index.py)、[test_evidence.py](../tests/test_evidence.py) | 0/0・NA・適用未決を別集計。 |
| AT-027 | MVP | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) | [test_reviews.py](../tests/test_reviews.py)、[test_resolver.py](../tests/test_resolver.py)、[browser_spec_review_staleness.py](../tests/browser_spec_review_staleness.py) | Edgeで承認後の仕様変更、要再確認表示、旧承認履歴の参照を確認。独立承認は未実施。 |
| AT-028 | M4 | [#35](https://github.com/yn217/AEL--Semiconductor/issues/35) | [check_diagram_editor_roundtrip.py](../tests/contracts/check_diagram_editor_roundtrip.py)（契約候補・固定mock） | M4。要素ID・版の往復を固定mockで試験（[#191](https://github.com/yn217/AEL--Semiconductor/issues/191)）。既存エディタとの実測、波形サイクルへのジャンプは未実施。 |
| AT-029 | M3 | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | [test_semiconductor_model.py](../tests/test_semiconductor_model.py) | M3 対象。複数インスタンス構成の追加確認 |
| AT-030 | MVP | [#24](https://github.com/yn217/AEL--Semiconductor/issues/24) | [test_evidence.py](../tests/test_evidence.py) | ランの成功かつ対象パタン未判定の対照を確認。 |
| UIA-01 | MVP/UI | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) | [viewer_markdown.py](../tests/viewer_markdown.py)、[viewer_spec_selection.py](../tests/viewer_spec_selection.py) | 受入条件全体への適合は独立確認が必要 |
| UIA-02 | MVP/UI | [#1](https://github.com/yn217/AEL--Semiconductor/issues/1) | [viewer_smoke.py](../tests/viewer_smoke.py)、[viewer_keyboard.py](../tests/viewer_keyboard.py) | 初見の設計者が説明なしで操作した正答/クリック数を測定。 |
| UIA-03 | MVP/UI | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) | [viewer_artifact_tabs.py](../tests/viewer_artifact_tabs.py) | 受入条件全体への適合は独立確認が必要 |
| UIA-04 | MVP/UI | [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) | [viewer_impact.py](../tests/viewer_impact.py)、[viewer_compact_impact.py](../tests/viewer_compact_impact.py) | 受入条件全体への適合は独立確認が必要 |
| UIA-05 | MVP/UI | [#22](https://github.com/yn217/AEL--Semiconductor/issues/22) | [viewer_smoke.py](../tests/viewer_smoke.py) | FIFOの同時動作は実RTL証拠あり。説明とUIの独立確認は別。 |
| UIA-06 | MVP/UI | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) | [viewer_layout.py](../tests/viewer_layout.py)、[test_theme_contrast.py](../tests/test_theme_contrast.py) | 画面幅縮小は実ズームを代替しない。 |
| UIA-07 | MVP/UI | [#24](https://github.com/yn217/AEL--Semiconductor/issues/24) | [test_evidence.py](../tests/test_evidence.py)、[viewer_review.py](../tests/viewer_review.py) | 受入条件全体への適合は独立確認が必要 |
| UIA-08 | MVP/UI | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) | [test_source_columns.py](../tests/test_source_columns.py)、[test_source_range.py](../tests/test_source_range.py)、[viewer_markdown.py](../tests/viewer_markdown.py) | 受入条件全体への適合は独立確認が必要 |
| UIA-09 | MVP/UI | [#17](https://github.com/yn217/AEL--Semiconductor/issues/17) | [viewer_selection_burst.py](../tests/viewer_selection_burst.py)、[viewer_index_cancel.py](../tests/viewer_index_cancel.py)、[test_reviews.py](../tests/test_reviews.py) | PR #6/#11は一部の遅延応答を検証。索引中断・承認競合は別。 |
| UIA-10 | MVP/UI | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) | [capture_workbench_evidence.py](../tests/capture_workbench_evidence.py) | 生成した操作録画とスクリーンショットの対象版照合、独立レビュー、PR 添付が必要 |

## 組合せ追加受入36件

[M2の候補台帳](../tests/contracts/m2-combination-acceptance-map.json)を優先。参考結果のある項目も正式な受入済みにしない。

| ID | 段階 / 適用範囲 | 主担当 | 原文の受入条件 | 現況 |
|---|---|---|---|---|
| DT-AT-01 | M2 / full | [#27](https://github.com/yn217/AEL--Semiconductor/issues/27) | [12行/24行の件数と期待値を独立oracleで確認。](../docs/33-decision-table-workbench.md) | 24行は実RTL記録あり。UIと独立期待値の受入は別。 |
| DT-AT-02 | M2 / full | [#27](https://github.com/yn217/AEL--Semiconductor/issues/27) | [仕様規則の一部を取り除いた隔離fixtureで欠落候補、矛盾規則で競合を表示。](../docs/33-decision-table-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| DT-AT-03 | M2 / full | [#27](https://github.com/yn217/AEL--Semiconductor/issues/27) | [同一行の出力ごとに異なる欠落/根拠/検証状態を確認。](../docs/33-decision-table-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| DT-AT-04 | M2 / full | [#27](https://github.com/yn217/AEL--Semiconductor/issues/27) | [空白、0、保持、dont_care、X/Z、対象外を区別。](../docs/33-decision-table-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| DT-AT-05 | M2 / full | [#27](https://github.com/yn217/AEL--Semiconductor/issues/27) | [行/セルから仕様/RTL/パタンを逆引きし、版とprofileを維持。](../docs/33-decision-table-workbench.md) | 旧版で候補RTLジャンプのみ確認。版/Profileの全確認は別。 |
| DT-AT-06 | M2 / full | [#27](https://github.com/yn217/AEL--Semiconductor/issues/27) | [条件追加・変更で新規行と旧承認の影響を差分表示。](../docs/33-decision-table-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| DT-AT-07 | M2 / full | [#27](https://github.com/yn217/AEL--Semiconductor/issues/27) | [大規模展開の中断や部分評価を明示。架空のPASSや仕様を生成しない。](../docs/33-decision-table-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| DT-AT-08 | M2 / full | [#27](https://github.com/yn217/AEL--Semiconductor/issues/27) | [不足のみ表示、2軸マトリクス、キーボード選択、CSV出力。実ブラウザで確認。](../docs/33-decision-table-workbench.md) | 旧版で絞込み・複数セル選択。CSV・キーボード全条件は別。 |
| OPC-AT-01 | M2 / full | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) | [真理値表だけでなく同時/前後/重複/中断のタブ、動作ペアマトリクスとシナリオ表がある。](../docs/34-operation-combination-workbench.md) | 旧版に動作マトリクスの記録。全タブは未受入。 |
| OPC-AT-02 | M2 / full | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) | [同時Full read/writeとread→次edge writeを区別し、8→7→8のシーケンスを原文に照合。](../docs/34-operation-combination-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| OPC-AT-03 | M5 / l2_mshr_fixture | [#36](https://github.com/yn217/AEL--Semiconductor/issues/36) | [L2 MSHRのmerge/refill同時とfree/alloc同時を別条件にする（M5 fixture連携）。](../docs/34-operation-combination-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| OPC-AT-04 | M3/M5 / axi_noc_fixtures | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | [AXI/NoCのVALID提示と受理、tail/LAST stallを区別（M3/M5）。](../docs/34-operation-combination-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| OPC-AT-05 | M2 / full | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) | [同一動作の異transaction、同一/異資源、順序逆転を見える化。](../docs/34-operation-combination-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| OPC-AT-06 | M2 / full | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) | [隔離fixtureの未定義期待/優先順位競合を発見し、正本は変えない。](../docs/34-operation-combination-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| OPC-AT-07 | M2 / full | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) | [期待の各セルから仕様/RTL/検証パタン/SVAへジャンプし、候補と承認を区別。](../docs/34-operation-combination-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| OPC-AT-08 | M2 / manual_only | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) | [3動作以上のケースと未展開範囲、探索上限を明示。](../docs/34-operation-combination-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| OPC-AT-09 | M3 / multi_domain | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | [異domainのedgeを無根拠に同時扱いしない（M3）。](../docs/34-operation-combination-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| OPC-AT-10 | M2 / full | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) | [未実施/旧版/FAIL、仕様欠落、計画不足を混同しない。](../docs/34-operation-combination-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| OPC-AT-11 | M2 / full | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) | [操作ペア・シーケンスの全体/不足のみ表示、キーボード、CSV/JSON出力を実ブラウザで確認。](../docs/34-operation-combination-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| EXP-AT-01 | M2 / manual_only | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [10 Operationの骨格55/100、三つ組220を独立oracleと比較。](../docs/35-operation-extraction-and-exploration.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| EXP-AT-02 | M4 / ai_worker | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | [50件超のキューでAIが途中終了しても未処理が残る。](../docs/35-operation-extraction-and-exploration.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| EXP-AT-03 | M2 / full | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [同時対称のみ統合し順序逆転・異transaction・異資源を保持。](../docs/35-operation-extraction-and-exploration.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| EXP-AT-04 | M2 / full | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [途中停止/再起動/lease切れでcursor欠落・二重登録なし。](../docs/35-operation-extraction-and-exploration.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| EXP-AT-05 | M2 / full | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [仕様変更で新plan版、旧結果stale、差分再評価。](../docs/35-operation-extraction-and-exploration.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| EXP-AT-06 | M3 / solver | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | [SAT/UNSAT/UNKNOWN/TIMEOUT、boundedとunboundedを区別（M3）。](../docs/35-operation-extraction-and-exploration.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| EXP-AT-07 | M2 / manual_only | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [仕様の一部を未取得にしたfixtureで全抽出完了としない。](../docs/35-operation-extraction-and-exploration.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| EXP-AT-08 | M2 / manual_only | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [3動作以上の未探索領域を隠さない。](../docs/35-operation-extraction-and-exploration.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| EXP-AT-09 | M2 / full | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [RTL由来期待を仕様根拠として承認しない。](../docs/35-operation-extraction-and-exploration.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| EXP-AT-10 | M2 / manual_only | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [予算切れ、blocked、failedでも独立タスク継続、完了偽装なし。](../docs/35-operation-extraction-and-exploration.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| GREV-AT-01 | M2 / full | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [未定義候補と根拠未確認を別表示し、原文へ双方向ジャンプ。](../docs/36-specification-gap-review-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| GREV-AT-02 | M2 / full | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [競合規則を左右比較し、優先順位なしで期待を決定しない。](../docs/36-specification-gap-review-workbench.md) | `python tests/browser_decision_rule_review.py` で競合規則の並列表示と原文抜粋を確認。独立した正式受入は未確認。 |
| GREV-AT-03 | M2 / full | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [仕様修正案が正本に自動反映されない。](../docs/36-specification-gap-review-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| GREV-AT-04 | M2 / full | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [snapshot変更で旧案の競合を検出し再レビュー。](../docs/36-specification-gap-review-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| GREV-AT-05 | M2 / full | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [一つの期待の修正から複数義務・パタンへの影響を表示。](../docs/36-specification-gap-review-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| GREV-AT-06 | M2 / full | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [仕様解決済みでもRTL/検証未対応を残す。](../docs/36-specification-gap-review-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
| GREV-AT-07 | M2 / full | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | [キーボード、フィルタ、戻る操作、原文位置保持を実ブラウザで確認。](../docs/36-specification-gap-review-workbench.md) | 候補台帳では未実行。現行版の正式受入は未確認。 |
