# AEL M3〜M5 実装・受入の進捗照合

確認基準 [`da584fa`](https://github.com/yn217/AEL--Semiconductor/commit/da584fa451588d8a15a53900a41c73cef847bfa4) ｜ 進捗入口 [#13](https://github.com/yn217/AEL--Semiconductor/issues/13) ｜ [MVPの照合表](mvp-implementation-evidence-crosswalk.md) ｜ [全仕様の担当](specification-issue-map.md)

この記録はリポジトリのコード・仕様・fixture・既存証拠の照合。試験は再実行せず、候補を採用したり、MVPの受入に加えたりしない。表の「製品の一部」は機能の入出力が限定され、当該要求全体を満たすとの主張ではない。

## 結論と着手順

1. **M3の評価を止めているのは、複雑IPの実fixture。** 非同期FIFO・AXI Write Arbiterは指定のexampleに仕様Markdownが各1件、RTL/SVAは0件。[#47](https://github.com/yn217/AEL--Semiconductor/issues/47)、[#48](https://github.com/yn217/AEL--Semiconductor/issues/48) で分離した。M5のL2 MSHR・NoCも同じ段階。SoC統合より先に個別で「仕様→RTL→検証→証跡」を1本通す。
2. **M4は基盤の一部が動く。** 図面SVG・波形VCD・ローカルMCPはすでにコードあり。既存エディタとの選択/バージョン往復、AI判断の根拠・権限・再評価はこれと別。[#35](https://github.com/yn217/AEL--Semiconductor/issues/35)、[#43](https://github.com/yn217/AEL--Semiconductor/issues/43)。
3. **M5の性能は合成データの限定実測。** 1万要求・5万リンク・100万RTL行のCore計測はある。実SoCや100万候補のブラウザ込み性能ではない。[#37](https://github.com/yn217/AEL--Semiconductor/issues/37)。

## 後続REM 24件（M3 9件、M4 8件、M5 7件）

元台帳は [remaining-work.json](../tests/contracts/remaining-work.json)。既存の親Issueは維持し、表では詳細の照合先と具体的な不足を示す。M3の2 fixtureは親 [#33](https://github.com/yn217/AEL--Semiconductor/issues/33) の分割、元REMを追加計上しない。

| ID | 段階 | 仕様上の作業 | 担当 | 現状と根拠 | 残る受入・実装 |
|---|---|---|---|---|---|
| REM-032 | M3 | 共通IRとelaboration正式契約 | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | 製品の一部／[elaboration.py](../elaboration.py)、[test_elaboration.py](../tests/test_elaboration.py)、[92-elaborated-design.md](../docs/92-elaborated-design.md) | pyslang経路とinclude/generate/parameter/defineの試験コードあり。AT-029の同名module・異instance幅を実UIまで照合し、共通IRの正式採否を記録。 |
| REM-033 | M3 | 型付き式・4-state/unknown分離 | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | 製品の一部／[semiconductor_model.py](../semiconductor_model.py)、[spec_expression.py](../spec_expression.py)、[90-expression-engine.md](../docs/90-expression-engine.md) | 幅計算と限定文法はあり。4-state、unknown/unsupported、overflowの正式意味と実行比較を分ける。 |
| REM-034 | M3 | SAT/SMT・有界到達性・仮定 | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | 候補契約／[91-solver-reachability.md](../docs/91-solver-reachability.md)、[contracts/analysis-engine-cases.json](../tests/contracts/analysis-engine-cases.json) | Solver正式アダプターと実測証拠は未確認。前提・boundとSAT/UNSAT/UNKNOWN/TIMEOUTを区別。 |
| REM-035 | M3 | 高次組合せ・資源・非同期探索 | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | 参照検査あり・本体未照合／[condition-partition-exploration-contract.md](../docs/condition-partition-exploration-contract.md)、[contracts/check_partition_exploration.mjs](../tests/contracts/check_partition_exploration.mjs)、[multi-cycle-operation-exploration-contract.md](../docs/multi-cycle-operation-exploration-contract.md) | 条件区画・列挙ベクタはある。M3の高次・資源・異domain探索をM2手動ビューと分離。 |
| REM-036 | M3 | async FIFO RTL/SVA/パタン/oracle | [#47](https://github.com/yn217/AEL--Semiconductor/issues/47) | 仕様・参考Oracleのみ／[examples/async_fifo/specs/async_fifo.md](../examples/async_fifo/specs/async_fifo.md)、[async-fifo-event-oracle-contract.md](../docs/async-fifo-event-oracle-contract.md)、[contracts/async-fifo-event-vectors.json](../tests/contracts/async-fifo-event-vectors.json) | 対象ディレクトリにRTL/SVAなし。二方向の同期、別domain・リセットを実fixtureで確認。review-capture-async.jsonは非同期FIFOの実行報告ではない。 |
| REM-037 | M3 | AXI arbiter RTL/SVA/パタン/oracle | [#48](https://github.com/yn217/AEL--Semiconductor/issues/48) | 仕様のみ／参考シナリオあり／[examples/axi_write_arbiter/specs/axi_write_arbiter.md](../examples/axi_write_arbiter/specs/axi_write_arbiter.md)、[contracts/ip-oracle-scenarios.json](../tests/contracts/ip-oracle-scenarios.json) | 対象ディレクトリにRTL/SVAなし。AW/W/Bの順序・owner・stallを実fixture化。 |
| REM-038 | M3 | UVM・Coverage・Formal証跡adapter | [#33](https://github.com/yn217/AEL--Semiconductor/issues/33) | 製品の一部／[uvm_adapter.py](../uvm_adapter.py)、[test_uvm_adapter.py](../tests/test_uvm_adapter.py)、[evidence.py](../evidence.py)、[55-uvm-environment.md](../docs/55-uvm-environment.md) | 静的UVM構造とEvidenceRun取り込みあり。外部UVMラン・機能Coverage・Formal各方式の正規化と実データ受入は別。 |
| REM-039 | M3 | CSR/FSM/メモリ/割込み契約実装 | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 製品の一部／[semiconductor_model.py](../semiconductor_model.py)、[37-register-map-workbench.md](../docs/37-register-map-workbench.md)、[41-fsm-contract.md](../docs/41-fsm-contract.md)、[42-memory-contract.md](../docs/42-memory-contract.md)、[45-interrupt-contract.md](../docs/45-interrupt-contract.md) | 基礎Component契約とポート照合はあり。CSR/FSM/メモリ/割込みの個別動作から実パタン・証跡まで確認。 |
| REM-040 | M3 | CDC/RDC・構成・interface整合性 | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 製品の一部／[hierarchy.py](../hierarchy.py)、[sdc_inspect.py](../sdc_inspect.py)、[sarif_adapter.py](../sarif_adapter.py)、[40-clock-reset-domain-workbench.md](../docs/40-clock-reset-domain-workbench.md) | 静的参照と診断取り込みはある。CDC/RDCのルール解析・実domain構成の受入を取り込み成功と区別する。 |
| REM-041 | M4 | SourceUnit棚卸し・AI仕様作成/レビュー | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補・関連コード／[verification-obligation-discovery-contract.md](../docs/verification-obligation-discovery-contract.md)、[79-ai-spec-authoring.md](../docs/79-ai-spec-authoring.md)、[task_router.py](../task_router.py) | 既存のRTL候補タスクと、全仕様SourceUnit棚卸し・AI仕様ドラフト・独立レビューの完遂は別。 |
| REM-042 | M4 | 検証生成永続キュー・50件停止試験 | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 製品の一部／[14-ai-harness.md](../docs/14-ai-harness.md)、[35-operation-extraction-and-exploration.md](../docs/35-operation-extraction-and-exploration.md)、[long-running-agent-recovery-contract.md](../docs/long-running-agent-recovery-contract.md) | RTL候補ジョブには保存・再開あり。検証パタン生成キューで50件超・途中停止・失効を別実証。 |
| REM-043 | M4 | 同値/包含・独立反証・統合 | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補・参照検査／[verification-gap-refutation-contract.md](../docs/verification-gap-refutation-contract.md)、[verification-pattern-reduction-contract.md](../docs/verification-pattern-reduction-contract.md)、[contracts/check_pattern_reduction.mjs](../tests/contracts/check_pattern_reduction.mjs) | 候補間の同値・包含・独立反証が製品内で再現できるか未確認。削減結果と根拠・義務の対応を残す。 |
| REM-044 | M4 | モデルadapter・送信許可・予算 | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 製品の一部／[providers.py](../providers.py)、[test_providers.py](../tests/test_providers.py)、[14-ai-harness.md](../docs/14-ai-harness.md) | モデルのルーティング・送信許可の実装あり。予算・再試行上限・timeoutを含む全契約は未完（14の現行記述）。実プロバイダー通信試験なし。 |
| REM-045 | M4 | AI評価セット・誤報/漏れ測定 | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補・評価契約／[88-ai-quality-regression.md](../docs/88-ai-quality-regression.md)、[contracts/ai-harness-cases.json](../tests/contracts/ai-harness-cases.json) | 固定評価セットの誤報・漏れ・判断差を実行ログと独立ラベルで確認。候補ベクタ数では完了にしない。 |
| REM-046 | M4 | Diagram Harness/Editor契約スパイク | [#35](https://github.com/yn217/AEL--Semiconductor/issues/35) | 製品の一部／[diagram.py](../diagram.py)、[test_diagram.py](../tests/test_diagram.py)、[17-diagram-timing-and-diff-viewer.md](../docs/17-diagram-timing-and-diff-viewer.md) | 登録済みSVG、固定要素IDから仕様/原文アンカーへ移動できる。版付き往復は契約候補（未採用）を[固定mock試験](../tests/contracts/check_diagram_editor_roundtrip.py)で確認（[#191](https://github.com/yn217/AEL--Semiconductor/issues/191)）。実エディタとの相互運用は未実測。要素削除時は欠落IDを分離し、正常要素の表示と関連取得を維持する。 |
| REM-047 | M4 | Timing Chart Editor契約スパイク | [#35](https://github.com/yn217/AEL--Semiconductor/issues/35) | 製品の一部／[waveform.py](../waveform.py)、[test_waveform.py](../tests/test_waveform.py)、[timing_binding.py](../timing_binding.py)、[test_timing_binding.py](../tests/test_timing_binding.py)、[test_timing_binding_http.py](../tests/test_timing_binding_http.py)、[check_timing_editor_roundtrip.py](../tests/contracts/check_timing_editor_roundtrip.py)（契約候補・固定mock）、[17-diagram-timing-and-diff-viewer.md](../docs/17-diagram-timing-and-diff-viewer.md) | 読み取りVCD、索引、カーソル、RTL検索あり。版固定の信号ID・cycle↔tick対応と異版拒否は製品の一部（試験あり）。実Timing Chart Editorとの選択往復・相互運用は契約候補のみで未実装。独立受入なし。 |
| REM-048 | M4 | MCP・選択同期・版照合 | [#35](https://github.com/yn217/AEL--Semiconductor/issues/35) | 製品の一部／[sael_mcp.py](../sael_mcp.py)、[test_mcp.py](../tests/test_mcp.py)、[95-external-integration.md](../docs/95-external-integration.md) | ローカルのstdio読み取りMCPと試験あり。外部選択同期・版照合の共通契約と実クライアント往復は別。 |
| REM-049 | M5 | L2 MSHR RTL/SVA/パタン/oracle | [#36](https://github.com/yn217/AEL--Semiconductor/issues/36) | 仕様のみ／参考シナリオあり／[examples/l2_mshr/specs/l2_mshr.md](../examples/l2_mshr/specs/l2_mshr.md)、[contracts/ip-oracle-scenarios.json](../tests/contracts/ip-oracle-scenarios.json) | RTL/SVA/smoke testbenchは存在するがVerilator実行は未達（試験はskip）。fixture試験は合格。同一lineのmerge/refill/free割当を別条件で独立oracleへ（未達）。 |
| REM-050 | M5 | NoC credit RTL/SVA/パタン/oracle | [#36](https://github.com/yn217/AEL--Semiconductor/issues/36) | 評価用RTL・smoke testbench・SVA・Oracleの試作あり／[examples/noc_credit/rtl/](../examples/noc_credit/rtl/)（6モジュール）、[noc_credit_smoke_tb.sv](../examples/noc_credit/verif/noc_credit_smoke_tb.sv)、[noc_credit_sva.sv](../examples/noc_credit/verif/noc_credit_sva.sv)、[noc_credit_oracle.py](../examples/noc_credit/verif/noc_credit_oracle.py)、[test_noc_credit_rtl.py](../tests/test_noc_credit_rtl.py)、[test_noc_credit_oracle.py](../tests/test_noc_credit_oracle.py) | 未達。この環境では `python -m unittest discover -s tests -p test_noc_credit_rtl.py` が 3件 skip（Ran 3, OK skipped=3）。Verilator の lint・smoke・故障対照は未実行（`verilator --version` の実行が権限で拒否され、版も未確認）。RTL trace の Oracle 検査、tail 受理時のみ owner 解放の RTL 証跡、SVA の実行（#208）は未実施。Python の ReferenceModel 試験は RTL の証跡ではない。 |
| REM-051 | M5 | 総合SoC接続・独立oracle | [#36](https://github.com/yn217/AEL--Semiconductor/issues/36) | 候補契約／[99-soc-evaluation-fixture.md](../docs/99-soc-evaluation-fixture.md)、[contracts/system-integration-oracles.json](../tests/contracts/system-integration-oracles.json) | 提案されているexamples/soc_eval製品fixtureなし。4 IPの個別受入・bridge契約の後に統合。 |
| REM-052 | M5 | 性能/電力/DFT/RAS/Chiplet/Coherency | [#36](https://github.com/yn217/AEL--Semiconductor/issues/36) | 個別仕様と関連コード／[46-ras-contract.md](../docs/46-ras-contract.md)、[47-power-contract.md](../docs/47-power-contract.md)、[48-performance-contract.md](../docs/48-performance-contract.md)、[49-dft-contract.md](../docs/49-dft-contract.md)、[52-coherency-contract.md](../docs/52-coherency-contract.md)、[53-chiplet-contract.md](../docs/53-chiplet-contract.md) | 複合SoCの性能・電力・DFT・RAS・Chiplet・Coherencyの実績を設計案や限られたEDA CSVと混同しない。 |
| REM-053 | M5 | DOCX/PDF・STA/CDC等adapter | [#37](https://github.com/yn217/AEL--Semiconductor/issues/37) | 製品の一部／[document_source.py](../document_source.py)、[eda_report.py](../eda_report.py)、[sdc_inspect.py](../sdc_inspect.py)、[16-document-import-and-viewer.md](../docs/16-document-import-and-viewer.md)、[25-eda-constraints-and-evidence.md](../docs/25-eda-constraints-and-evidence.md) | DOCX/PDFテキスト抽出と出所marker、EDA CSV/SARIF/静的SDCはあり。元ページ忠実表示・OCR・UPF実行や商用STA/CDC生レポートは別。 |
| REM-054 | M5 | 大規模性能・100万候補ストレス | [#37](https://github.com/yn217/AEL--Semiconductor/issues/37) | 合成ベンチ実行記録あり／[benchmarks/core-p0-2026-12-18.md](../docs/benchmarks/core-p0-2026-12-18.md)、[evidence/browser/README.md](../evidence/browser/README.md)、[96-performance-scale.md](../docs/96-performance-scale.md) | 1万要求・5万リンク・100万RTL行は合成データ。Core・HTTP・描画を分離し、100万候補と実SoCの性能受入は別。 |
| REM-055 | M5 | backup/restore・schema移行・release判定 | [#37](https://github.com/yn217/AEL--Semiconductor/issues/37) | 配布実装・復旧候補／[release_bundle.py](../release_bundle.py)、[test_release_bundle.py](../tests/test_release_bundle.py)、[98-backup-recovery.md](../docs/98-backup-recovery.md)、[contracts/check_m2_migration_rehearsal.py](../tests/contracts/check_m2_migration_rehearsal.py) | 配布・検証はあるが、実案件のバックアップ復元、複数DBの移行・ロールバック・release判定を新規に実証。 |

## PRD SHOULD 8件

| 要求 | 概要 | 担当 | 既存コード/試験 | 残る境界 |
|---|---|---|---|---|
| PRD-016 | DOCX/PDF仕様を元文書の版・ページ・範囲とともに参照（PDF OCRは要確認扱い） | [#37](https://github.com/yn217/AEL--Semiconductor/issues/37) | [document_source.py](../document_source.py)、[16-document-import-and-viewer.md](../docs/16-document-import-and-viewer.md) | 抽出と出所保持はあり。ページ忠実性/OCRは別。 |
| PRD-017 | Elaboration後の階層、generate、parameter、package、マクロを解決 | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | [elaboration.py](../elaboration.py)、[test_elaboration.py](../tests/test_elaboration.py) | 限定階層・generate、parameter、defineの試験コードあり。M3全受入は別。 |
| PRD-018 | 回路図、波形、タイミングチャートを同じ選択コンテキストで表示 | [#35](https://github.com/yn217/AEL--Semiconductor/issues/35) | [diagram.py](../diagram.py)、[waveform.py](../waveform.py)、[17-diagram-timing-and-diff-viewer.md](../docs/17-diagram-timing-and-diff-viewer.md) | 内部SVG/VCDと外部Timing Chart Editor同期を分離。 |
| PRD-019 | UVMのclass、sequence、task、covergroup、SVA propertyを解析 | [#33](https://github.com/yn217/AEL--Semiconductor/issues/33) | [uvm_adapter.py](../uvm_adapter.py)、[test_uvm_adapter.py](../tests/test_uvm_adapter.py) | 静的抽出あり。実UVM/SVA/coverageとの通しを判定。 |
| PRD-020 | SDC/UPF、CDC/RDC、STA、電力、性能、Lint証跡へのアダプター | [#37](https://github.com/yn217/AEL--Semiconductor/issues/37) | [25-eda-constraints-and-evidence.md](../docs/25-eda-constraints-and-evidence.md)、[test_eda_report.py](../tests/test_eda_report.py) | CSV/SARIF/静的SDCに対応。商用生形式、Tcl/UPF実行は別。 |
| PRD-021 | 検証観点の適用表とパタン生成候補を提供、適用除外の理由を管理 | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | [verification-obligation-discovery-contract.md](../docs/verification-obligation-discovery-contract.md)、[coverage_report.py](../coverage_report.py) | 観点の集計基盤あり。自動候補、除外理由の独立受入は別。 |
| PRD-022 | MCP経由でAIが対象の仕様と必要なコード範囲を取得 | [#35](https://github.com/yn217/AEL--Semiconductor/issues/35) | [sael_mcp.py](../sael_mcp.py)、[test_mcp.py](../tests/test_mcp.py) | stdio読み取りあり。外部ワークフローの許可と対象範囲を照合。 |
| PRD-023 | 仕様の人間向けHTML/Markdown出力、レビュー用CSV/JSON出力 | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) | [review_export.py](../review_export.py)、[test_review_export.py](../tests/test_review_export.py)、[review-export-contract.md](../docs/review-export-contract.md) | 限定レビュー出力コードあり。EXTの全帳票種と正式判定は別。 |

## 拡張候補60件の扱い

全IDは [候補台帳](../tests/contracts/extended-specification-roadmap.json) の proposed を保持。関連実装が既にある項目は見つかった範囲を注記し、候補契約そのものの実装・採否・正式受入と分ける。その他は「未照合」であり「未実装」の断定ではない。

| ID | 原文 | 照合先 | 根拠レベル |
|---|---|---|---|
| EXT-101 | [設計意図・判断](../docs/design-intent-rule-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-102 | [禁止事項・不変条件](../docs/design-intent-rule-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-103 | [仕様変更整合](../docs/spec-change-consistency-contract.md) | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-104 | [仕様RTL意味比較](../docs/spec-rtl-semantic-comparison-contract.md) | [#31](https://github.com/yn217/AEL--Semiconductor/issues/31) | 意味比較の周辺コード・STR候補あり |
| EXT-105 | [暗黙仕様](../docs/implicit-specification-gap-contract.md) | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-106 | [IP間矛盾](../docs/ip-cross-consistency-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-107 | [曖昧性](../docs/implicit-specification-gap-contract.md) | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-108 | [半導体DSL](../docs/semiconductor-rule-dsl-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-109 | [固有ルール](../docs/project-design-rule-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-110 | [既存設計導入](../docs/legacy-design-onboarding-contract.md) | [#37](https://github.com/yn217/AEL--Semiconductor/issues/37) | 既存導入・文書抽出など部分あり |
| EXT-111 | [Cycle契約](../docs/cycle-accurate-temporal-contract.md) | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-112 | [信号有効条件](../docs/signal-validity-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-113 | [Transactionライフサイクル](../docs/transaction-lifecycle-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-114 | [Bit Mapping](../docs/bit-mapping-trace-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-115 | [資源所有権](../docs/resource-ownership-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-116 | [Backpressure](../docs/backpressure-propagation-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-117 | [Deadlock/Livelock](../docs/deadlock-livelock-analysis-contract.md) | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-118 | [構成差分](../docs/parameter-variant-exploration-contract.md) | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | elaborationの構成処理あり |
| EXT-119 | [HW/FW整合](../docs/hw-fw-consistency-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-120 | [IP再利用](../docs/ip-reuse-product-variant-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-121 | [設計空間探索](../docs/architecture-design-space-exploration-contract.md) | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-122 | [帯域Latency](../docs/performance-model-execution-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-123 | [クロック電力物理契約](../docs/clock-power-physical-consistency-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-124 | [ECO](../docs/eco-change-impact-contract.md) | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-125 | [IP統合](../docs/ip-integration-review-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-126 | [生成漏れ反証](../docs/verification-gap-refutation-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-127 | [複数Cycle組合せ](../docs/multi-cycle-operation-exploration-contract.md) | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-128 | [到達性](../docs/reachability-exclusion-contract.md) | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-129 | [Checker正当性](../docs/checker-correctness-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) | 参考ランナーあり。本番checker証明とは別 |
| EXT-130 | [実刺激一致](../docs/stimulus-conformance-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-131 | [最小反例](../docs/counterexample-minimization-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-132 | [不具合履歴](../docs/defect-knowledge-regression-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-133 | [UVM/SVA変換](../docs/verification-code-generation-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-134 | [Coverage差分](../docs/coverage-delta-analysis-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) | coverage基盤あり。差分契約は別 |
| EXT-135 | [残留Transaction](../docs/residual-transaction-drain-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-136 | [AIルール遵守](../docs/ai-change-gate-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-137 | [作業前契約](../docs/ai-change-gate-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-138 | [編集後強制検査](../docs/ai-change-gate-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-139 | [独立解釈比較](../docs/independent-interpretation-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-140 | [長時間復旧](../docs/long-running-agent-recovery-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | RTLジョブの保存・再開あり |
| EXT-141 | [AI競合](../docs/parallel-agent-conflict-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-142 | [却下案管理](../docs/design-intent-rule-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-143 | [Context依存](../docs/context-dependency-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-144 | [信頼性根拠](../docs/ai-evidence-reliability-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-145 | [決定論的検査](../docs/deterministic-check-engine-contract.md) | [#21](https://github.com/yn217/AEL--Semiconductor/issues/21) | オフラインCLI基盤あり。EXT受入は別 |
| EXT-146 | [増分RTL解析](../docs/incremental-rtl-analysis-contract.md) | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) | 構文状態の限定性能記録あり |
| EXT-147 | [Graph高速探索](../docs/graph-fast-search-contract.md) | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-148 | [組合せ高速化](../docs/combination-fast-exploration-contract.md) | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) | プレビューのページング・候補実装あり |
| EXT-149 | [Project Worktree](../docs/project-worktree-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-150 | [Plugin SDK](../docs/plugin-sdk-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-151 | [テンプレートIPカタログ](../docs/template-ip-catalog-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-152 | [EDA互換](../docs/eda-compatibility-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) | CSV/SARIF/静的SDCの部分あり |
| EXT-153 | [レビュー出力](../docs/review-export-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) | 限定レビュー出力あり |
| EXT-154 | [操作履歴](../docs/operation-history-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-155 | [自動整合監査](../docs/continuous-consistency-audit-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) | 横断監査用資料あり。製品常時監査とは別 |
| EXT-156 | [AI判断・レビューGUI](../docs/ai-review-workbench-contract.md) | [#43](https://github.com/yn217/AEL--Semiconductor/issues/43) | 一般確認ドックの実装はAI判断画面ではない |
| EXT-157 | [サブスクリプションAI連携](../docs/ai-review-workbench-contract.md) | [#43](https://github.com/yn217/AEL--Semiconductor/issues/43) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-158 | [AI質問・回答管理](../docs/ai-review-workbench-contract.md) | [#43](https://github.com/yn217/AEL--Semiconductor/issues/43) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-159 | [複数AI判断比較](../docs/ai-review-workbench-contract.md) | [#43](https://github.com/yn217/AEL--Semiconductor/issues/43) | 候補仕様。製品実装・受入の独立判定は未確定。 |
| EXT-160 | [AI判断結果の鮮度・再評価](../docs/ai-review-workbench-contract.md) | [#43](https://github.com/yn217/AEL--Semiconductor/issues/43) | 候補仕様。製品実装・受入の独立判定は未確定。 |
