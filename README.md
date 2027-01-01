# AEL-Semiconductor

日本語 | [English](README.en.md)

半導体の仕様書、RTL（回路の記述コード）、検証パタンを並べて確認するためのローカル Web ツールです。

たとえば「FIFO が空のとき読み出しを受け付けない」という要求を選ぶと、対応する SystemVerilog の条件式や検証パタンを原文で確認できます。関連付けをたどり、候補をレビューして、仕様と実装の食い違いや検証の抜けを調べる作業を支援します。

## できること

- 仕様と RTL、検証パタン、SVA（アサーション）を左右に並べて比較する
- 要求から関連するコードへ、コードから要求へ移動する
- 関連付け候補と承認済みリンクを区別し、根拠を確認してレビューする

原文は読み取り専用です。候補リンクは検証の PASS を意味しません。起動だけでシミュレーターが実行されることもありません。

## すぐに試す

Python 3.10 以上と Chrome または Edge を用意します。リポジトリのルートで次を実行してください。

```powershell
python -m pip install -r requirements.txt
python serve.py
```

ブラウザで [http://127.0.0.1:8765/](http://127.0.0.1:8765/) を開きます。停止は起動した端末で Ctrl+C を押します。初回の依存取得にはネットワーク接続が必要です。

同期 FIFO のデモで REQ-FIFO-003-A を選び、候補への追従を有効にして RTL と検証パタンを確認してください。RTL ペインを固定すると、別の要求を選んでも比較対象を維持できます。

別のプロジェクトを開く場合は `python serve.py --project <project-root> --profile <profile-id>`、ポートを変える場合は `python serve.py --port 9000` を使用します。詳しくは `python serve.py --help` と [導入・運用ガイド](docs/32-installation-and-operations.md) を参照してください。

## Workbench スクリーンショット

同期 FIFO の DEMO fixture を使った実ブラウザ操作です。候補リンクと検証実行証跡は区別して表示しています。

### 仕様比較と RTL 固定

REQ-FIFO-003 を選択し、RTL 比較を REQ-FIFO-002 に固定した Edge の画面です。

![仕様比較と RTL 固定・ライト](evidence/browser/workspace-pinned/pinned-comparison-light.png)

[ダーク表示](evidence/browser/workspace-pinned/pinned-comparison-dark.png)

### 仕様レビュー

FIFO fixture の固定レビューキュー、原文抜粋、判断 Draft を実ブラウザで操作した画面です。

![仕様レビュー・ライト](docs/screenshots/spec-review/spec-review-light.png)

[ダーク表示](docs/screenshots/spec-review/spec-review-dark.png)

### 比較プリセットと仕様・検証パタン

比較の組合せを「仕様 / 検証パタン」に切り替えた画面です。

![仕様と検証パタンの比較・ライト](evidence/browser/compare-preset-light.jpg)

[ダーク表示](evidence/browser/compare-preset-dark.jpg)

検証パタン比較ではRTL専用の関連範囲操作を非表示にします。[ライト](evidence/browser/spec-pattern-light.jpg) · [ダーク](evidence/browser/spec-pattern-dark.jpg)

### 仕様と RTL の照合

![仕様と RTL の照合](evidence/browser/mvp-review/dark-spec-rtl.png)

[ライト表示](evidence/browser/mvp-review/light-spec-rtl.png) · [複数関連範囲](evidence/browser/mvp-review/dark-multiple-links.png)

### 仕様と検証パタン

![仕様と検証パタン](evidence/browser/mvp-review/dark-spec-pattern.png)

[ライト表示](evidence/browser/mvp-review/light-spec-pattern.png) · [SVA照合](evidence/browser/mvp-review/dark-spec-sva.png) · [検証マトリクス](evidence/browser/mvp-review/dark-matrix.png)

[操作記録と画像ハッシュ](evidence/browser/mvp-review/capture.json)。独立レビューは未承認です。

### 以前の画面記録

同期 FIFO の DEMO fixture を使用した画面例です。2026-12-21 に Edge で操作して撮影しました。照合範囲には未承認の候補を含みます。検証の実行証跡は未実施として表示しています。

### 仕様と RTL の複数範囲比較

![仕様と RTL の複数範囲比較](docs/images/workbench/spec-rtl.png)

関連線を本文の外側に配置した比較画面の実操作例。FIFO の未承認候補を表示しています。
[ダーク](docs/images/workbench/trace-gutters-dark.png) /
[ライト](docs/images/workbench/trace-gutters-light.png)。
`python tests/capture_trace_gutters.py` で再撮影できます。

### 仕様・RTL・検証パタンの3ペイン比較

1920×1080 のFIFOデモで、未承認のRTL候補を選択した画面です。
仕様とRTLの選択範囲を関連線で結び、右側で検証パタンを確認できます。

![3ペイン比較](evidence/browser/three-pane/three-pane-1920-dark.png)

[ライト表示](evidence/browser/three-pane/three-pane-1920-light.png)。
`python tests/browser_three_pane.py` で配置と縮小時の動作を確認できます。

### 仕様と検証パタン

![仕様と検証パタンの比較](docs/images/workbench/spec-pattern.png)

### RTL と SVA

![RTL と SVA の比較](docs/images/workbench/rtl-sva.png)

### 検証マトリクス

![要求と検証義務のマトリクス](docs/images/workbench/verification-matrix.png)

## UI／UX 再設計モックアップ

[仕様・RTL照合と条件組合せ・時系列分析のモックアップを見る](docs/mockups/workbench-ui/README.md)。画面構想の参考画像で、上記の実画面スクリーンショットとは区別しています。

### 仕様書と RTL の照合（構想）

![仕様書と RTL の照合モックアップ](docs/mockups/workbench-ui/01-spec-rtl.png)

### 条件組合せ・時系列分析（構想）

![条件組合せ・時系列分析モックアップ](docs/mockups/workbench-ui/02-combination-timing.png)

## 仕様書 v0.29（正規化参照実装）

| 文書 | 内容 |
|---|---|
| [01 製品・要求仕様](specifications/product/01-product-requirements.md) | 対象、設計原則、機能、非対象 |
| [02 データモデル・トレース仕様](specifications/traceability/02-trace-model.md) | ID、アンカー、関係、版管理、判定 |
| [03 Workbench UI/UX 詳細仕様](specifications/workbench/03-workbench.md) | 左右比較、双方向ハイライト、検証表、レビュー操作、画面品質 |
| [04 実装アーキテクチャ](specifications/architecture/04-architecture.md) | パーサ、CLI、API、MCP、セキュリティ |
| [05 検証・受入基準・ロードマップ](specifications/acceptance/05-acceptance.md) | FIFO実例、故障注入、性能、実装順序 |
| [06 Workbench ワイヤーフレーム](specifications/workbench/06-viewer-wireframes.md) | 具体的な画面配置と操作例 |
| [07 Workbench 実装詳細](specifications/workbench/07-workbench-interaction-detail.md) | 画面一覧、ペイン・タブ、双方向操作、画面品質、10受入基準 |
| [08 仕様書取り込み・仕様記述](specifications/specification-authoring/08-specification-authoring.md) | 正本、原文アンカー、要求の粒度、Import Wizard、版管理 |
| [09 検証パタン・検証計画](specifications/verification/09-verification-planning.md) | 16観点、検証義務、期待結果単位のリンクと証跡 |
| [10 関連付け解決・変更影響](specifications/traceability/10-link-resolution-and-impact.md) | SV構文アンカー、変更影響、レビュー状態 |
| [11 MVP実装指示](specifications/acceptance/11-mvp-implementation-plan.md) | 20開発タスク、依存、API契約、fixture、開発ルール |
| [12 半導体専用仕様記述言語](specifications/hardware/12-semiconductor-language.md) | 型、回路モデル、式、時間、単位、構成 |
| [13 SV/UVM/SVA解析](specifications/hardware/13-sv-ingestion-contract.md) | 解析段階、原文span、構文/シンボル/階層、技術スパイク |
| [14 AIハーネス](specifications/ai-harness/14-ai-harness.md) | 自動関連付け、検証義務キュー、独立レビュー、MCP |
| [15 IP別検証観点](specifications/verification/15-hardware-verification-library.md) | FIFO、CDC、Arbiter、AXI、Cache、NoC、DMA |
| [16 既存文書取り込み](specifications/traceability/16-document-import-and-viewer.md) | Excel/CSV、Word、PDFの原文比較とアンカー |
| [17 回路図・タイミング・差分ビュー](specifications/workbench/17-diagram-timing-and-diff-viewer.md) | 双方向選択、元図維持、波形、旧新版比較 |
| [18 大規模SoC・チーム運用](specifications/architecture/18-project-and-team-operation.md) | 複数IP、構成、Gitレビュー、CI、規模別試験 |
| [19 MVPスキーマ契約](specifications/data-model/19-schema-contract.md) | データ型、参照、検査順序、正規フィールド、診断 |
| [20 API・索引DB・CLI](specifications/integration/20-api-index-cli-contract.md) | API応答、snapshot、SQLite、コマンド、終了コード |
| [21 Workbenchコンポーネント](specifications/workbench/21-workbench-component-contract.md) | 画面部品、共通Viewer、状態管理、UI品質 |
| [22 評価fixture・テストオラクル](specifications/product/22-fixture-test-oracles.md) | 同期FIFO、12パタン、サイクル期待値、12故障注入 |
| [23 Workbenchビジュアルデザイン](specifications/workbench/23-workbench-visual-system.md) | デザイン基準、比較モード、レビュー操作、UX評価 |
| [24 検証網羅性アルゴリズム](specifications/verification/24-verification-completeness-algorithm.md) | 条件分割、分母、5指標、検証不足分類 |
| [25 設計制約・EDA結果](specifications/verification/25-eda-constraints-and-evidence.md) | SDC、STA、UPF、CDC/RDC、電力、面積、性能 |
| [26 AI精度評価・仕様作成レビュー](specifications/acceptance/26-evaluation-and-authoring-review.md) | 正解セット、precision/recall、仕様レビュー |
| [27 ブラウザ版Workbench](specifications/workbench/27-browser-workbench-runtime.md) | ブラウザUI、ローカル起動、配布、セキュリティ、E2E |
| [28 大規模検索・索引](specifications/performance/28-search-and-snapshot-engine.md) | snapshot整合性、増分索引、検索、逆引き |
| [29 ブラウザ比較作業シナリオ](specifications/workbench/29-browser-comparison-workflows.md) | 実fixture IDによる左右比較、候補、複数範囲、履歴 |
| [30 関連付けレビュー・差分画面](specifications/traceability/30-link-review-and-diff-detail.md) | リンク作成、複数範囲、承認、変更影響 |
| [31 複雑IP評価fixture](specifications/product/31-evaluation-ip-fixtures.md) | 非同期FIFO、AXI Write Arbiter、L2 MSHR、NoC Credit |
| [32 ブラウザ導入・運用](docs/32-installation-and-operations.md) | Windows/Linux導入、起動停止、障害復旧 |
| [33 組合せ検証・仕様漏れ探索](specifications/combination-analysis/33-decision-table-workbench.md) | 真理値表、期待値の欠落/競合、検証不足、セル単位の根拠 |
| [34 動作組合せ・時系列検証](specifications/combination-analysis/34-operation-combination-workbench.md) | 動作ペア、同時/順序/重複、資源競合、サイクル表示、3動作以上 |
| [35 動作抽出・組合せ探索](specifications/combination-analysis/35-operation-extraction-and-exploration.md) | 探索空間、永続キュー、到達性、停止条件 |
| [36 仕様漏れレビュー](specifications/specification-authoring/36-specification-gap-review-workbench.md) | 原文比較、修正案、影響、再評価 |
| [37 レジスタマップ・CSR仕様](specifications/hardware/37-register-map-workbench.md) | 半導体固有の記述・比較・検証契約 |
| [38 データパス・数値演算仕様](specifications/hardware/38-datapath-numeric-contract.md) | 半導体固有の記述・比較・検証契約 |
| [39 IP間インターフェース・接続契約](specifications/hardware/39-interface-contract-workbench.md) | 半導体固有の記述・比較・検証契約 |
| [40 クロック・リセット・CDC/RDC仕様](specifications/hardware/40-clock-reset-domain-workbench.md) | 半導体固有の記述・比較・検証契約 |
| [41 FSM・状態遷移](specifications/hardware/41-fsm-contract.md) | P0・拡張仕様初稿 |
| [42 メモリ・SRAM](specifications/hardware/42-memory-contract.md) | P0・拡張仕様初稿 |
| [43 Arbitration・Scheduling](specifications/hardware/43-arbitration-contract.md) | P1・拡張仕様初稿 |
| [44 Parameter・Configuration](specifications/hardware/44-configuration-contract.md) | P0・拡張仕様初稿 |
| [45 割込み・例外処理](specifications/hardware/45-interrupt-contract.md) | P1・拡張仕様初稿 |
| [46 ECC・Parity・RAS](specifications/hardware/46-ras-contract.md) | P1・拡張仕様初稿 |
| [47 電力ドメイン・低消費電力](specifications/hardware/47-power-contract.md) | P1・拡張仕様初稿 |
| [48 性能・帯域・Latency](specifications/hardware/48-performance-contract.md) | P1・拡張仕様初稿 |
| [49 DFT・Scan・MBIST](specifications/hardware/49-dft-contract.md) | P2・拡張仕様初稿 |
| [50 アドレス空間・メモリマップ](specifications/hardware/50-address-space-contract.md) | P1・拡張仕様初稿 |
| [51 Transaction・Ordering](specifications/hardware/51-transaction-ordering-contract.md) | P0・拡張仕様初稿 |
| [52 Cache Coherency・Memory Ordering](specifications/hardware/52-coherency-contract.md) | P1・拡張仕様初稿 |
| [53 Chiplet・Die間接続](specifications/hardware/53-chiplet-contract.md) | P2・拡張仕様初稿 |
| [54 SoC全体の仕様整合性](specifications/hardware/54-soc-consistency-contract.md) | P1・拡張仕様初稿 |
| [55 UVM環境構造](specifications/verification/55-uvm-environment.md) | P0・検証詳細初稿 |
| [56 検証パタン詳細記述](specifications/verification/56-verification-pattern-detail.md) | P0・検証詳細初稿 |
| [57 Functional Coverage](specifications/verification/57-functional-coverage.md) | P0・検証詳細初稿 |
| [58 Code Coverage](specifications/verification/58-code-coverage.md) | P1・検証詳細初稿 |
| [59 SVA・Assertion](specifications/verification/59-sva-assertion.md) | P0・検証詳細初稿 |
| [60 Formal Verification](specifications/verification/60-formal-verification.md) | P1・検証詳細初稿 |
| [61 シミュレーション波形解析](specifications/verification/61-waveform-analysis.md) | P0・検証詳細初稿 |
| [62 FAIL原因解析](specifications/verification/62-failure-analysis.md) | P0・検証詳細初稿 |
| [63 Regression管理](specifications/verification/63-regression-management.md) | P1・検証詳細初稿 |
| [64 Reference Model・Scoreboard](specifications/verification/64-reference-model-scoreboard.md) | P1・検証詳細初稿 |
| [65 検証除外・Waiver](specifications/verification/65-verification-waiver.md) | P1・検証詳細初稿 |
| [66 検証完了・Sign-off](specifications/verification/66-verification-signoff.md) | P0・検証詳細初稿 |
| [67 仕様書作成エディタ](specifications/traceability/67-spec-editor.md) | P0・GUI詳細初稿 |
| [68 検証パタン作成エディタ](specifications/verification/68-pattern-editor.md) | P0・GUI詳細初稿 |
| [69 RTLコードビューワー詳細](specifications/workbench/69-rtl-viewer.md) | P0・GUI詳細初稿 |
| [70 多画面比較・同期表示](specifications/workbench/70-multi-pane.md) | P0・GUI詳細初稿 |
| [71 トレースグラフ](specifications/traceability/71-trace-graph.md) | P0・GUI詳細初稿 |
| [72 検証Coverage Dashboard](specifications/workbench/72-coverage-dashboard.md) | P0・GUI詳細初稿 |
| [73 FSMビジュアルエディタ](specifications/workbench/73-fsm-editor.md) | P1・GUI詳細初稿 |
| [74 Transactionタイムライン](specifications/workbench/74-transaction-timeline.md) | P1・GUI詳細初稿 |
| [75 信号・データフロー追跡](specifications/workbench/75-signal-dataflow.md) | P1・GUI詳細初稿 |
| [76 レビュー・コメント画面](specifications/traceability/76-review-comments.md) | P1・GUI詳細初稿 |
| [77 Workspace・画面レイアウト](specifications/workbench/77-workspace-layout.md) | P0・GUI詳細初稿 |
| [78 GUI操作・アクセシビリティ](specifications/workbench/78-accessibility.md) | P1・GUI詳細初稿 |
| [79 AI仕様書作成ハーネス](specifications/ai-harness/79-ai-spec-authoring.md) | P0・AI詳細初稿 |
| [80 AI仕様書レビュー](specifications/ai-harness/80-ai-spec-review.md) | P0・AI詳細初稿 |
| [81 AI検証項目生成](specifications/ai-harness/81-ai-verification-generation.md) | P0・AI詳細初稿 |
| [82 検証項目の重複・同値判定](specifications/verification/82-verification-equivalence.md) | P0・AI詳細初稿 |
| [83 仕様網羅性の評価](specifications/traceability/83-spec-completeness.md) | P0・AI詳細初稿 |
| [84 RTLからの仕様候補抽出](specifications/traceability/84-rtl-intent-extraction.md) | P1・AI詳細初稿 |
| [85 AIエージェント分業](specifications/ai-harness/85-agent-orchestration.md) | P0・AI詳細初稿 |
| [86 AIコンテキスト管理](specifications/ai-harness/86-ai-context-management.md) | P0・AI詳細初稿 |
| [87 AI実行・モデル接続](specifications/ai-harness/87-ai-provider-adapter.md) | P1・AI詳細初稿 |
| [88 AI品質評価・回帰試験](specifications/ai-harness/88-ai-quality-regression.md) | P1・AI詳細初稿 |
| [89 半導体共通IR詳細](specifications/data-model/89-semiconductor-ir.md) | P0・基盤/統合初稿 |
| [90 式評価・条件解析エンジン](specifications/architecture/90-expression-engine.md) | P0・基盤/統合初稿 |
| [91 SAT/SMT・到達性解析](specifications/architecture/91-solver-reachability.md) | P0・基盤/統合初稿 |
| [92 RTL Elaborated Design解析](specifications/architecture/92-elaborated-design.md) | P0・基盤/統合初稿 |
| [93 EDAツールAdapter](specifications/integration/93-eda-adapter.md) | P1・基盤/統合初稿 |
| [94 スキーマ移行・互換性](specifications/data-model/94-schema-migration.md) | P0・基盤/統合初稿 |
| [95 外部ツール連携契約](specifications/integration/95-external-integration.md) | P1・基盤/統合初稿 |
| [96 性能・スケーラビリティ](specifications/performance/96-performance-scale.md) | P1・基盤/統合初稿 |
| [97 セキュリティ・機密情報保護](specifications/security/97-security-confidentiality.md) | P0・基盤/統合初稿 |
| [98 バックアップ・障害復旧](specifications/security/98-backup-recovery.md) | P0・基盤/統合初稿 |
| [99 総合評価用SoCプロジェクト](specifications/acceptance/99-soc-evaluation-fixture.md) | P1・基盤/統合初稿 |
| [100 製品統合仕様・最終受入基準](specifications/acceptance/100-product-integration-acceptance.md) | P0・基盤/統合初稿 |

[仕様書拡充計画（41〜100）](docs/specification-backlog.md)

01〜06は基本仕様、07〜11は詳細化したMVP仕様、12〜18は言語・解析・AI・文書・連携・運用の追加仕様。19〜22はMVP実装契約、23〜26は画面品質・検証計画・EDA連携・評価の追加仕様。27はブラウザ実行形態の必須仕様、28は検索・索引詳細。29〜32は比較操作・レビュー・評価IP・運用の詳細仕様。33/34はユーザー指定の組合せ検証機能。M2に手動の小規模決定表・動作組合せ画面を追加し、高度な自動探索は後続とする。35/36は33/34の探索・レビュー詳細。M2の手動機能をDEV-019/020に含め、solverはM3、AIはM4。37〜40はCSR・数値演算・IP間接続・クロック/リセットの後続拡張。MVPの範囲は11、後続機能は各文書の段階定義に従う。データ形式は19とschemasを旧例より優先する。画面の詳細は07を優先し、検証計画は09を参照。各文書は設計提案であり、実装済みの機能ではない。MUST は受入必須、SHOULD は推奨。数値目標はプロトタイプ計測で見直す。

## 機械可読契約・開発資料

| ファイル | 内容 |
|---|---|
| [project.schema.json](contracts/schemas/project.schema.json) | プロジェクト設定 |
| [record.schema.json](contracts/schemas/record.schema.json) | 10種類のMVPレコード |
| [openapi.json](contracts/api/openapi.json) | WorkbenchローカルAPI |
| [index-v1.sql](contracts/db/index-v1.sql) | SQLite索引DDL |
| [同期FIFO機能仕様](examples/sync_fifo/specs/fifo.md) | 評価用原文、受付条件表、サイクル定義 |
| [同期FIFOドラフト評価プロジェクト](examples/sync_fifo/README.md) | 参照RTL/SVA、12検証パタン、32 checkpoint/義務、実ファイルの候補トレース |
| [ブラウザE2Eシナリオ契約](tests/contracts/workbench-scenarios.json) | 10シナリオ、実fixture ID、未実行 |
| [非同期FIFO仕様](examples/async_fifo/specs/async_fifo.md) | M3評価用、2domain、Gray pointer、reset |
| [AXI Write Arbiter仕様](examples/axi_write_arbiter/specs/axi_write_arbiter.md) | M3評価用、AW/W/B、owner保持 |
| [L2 MSHR仕様](examples/l2_mshr/specs/l2_mshr.md) | M5評価用、同一line merge、資源競合 |
| [NoC Credit仕様](examples/noc_credit/specs/noc_credit.md) | M5評価用、VC credit、packet lock |
| [動作組合せ試験契約](tests/contracts/operation-combination-cases.json) | 同期FIFO 9ケース、4異常シナリオ（未実行） |
| [AGENTS.md](AGENTS.md) | Codex/Claude等への実装ルール |

これらは初期契約案。同期FIFOの参照ファイルと構造化ドラフトは作成済みだが、製品Core/Workbenchの実装、正式なschema/OpenAPI/DDL検証、RTLコンパイル・シミュレーションは未実施。最初にDEV-001で妥当性を確認する。追加の4 IPは機能仕様ドラフトのみでRTL・SVA・実行結果は未作成。

## 再編後の構成と全体回帰 (DIR-01〜08)

### Python ファイルの置き場所

ルートの Python ファイルは起動・配布用の3件に限定しています。MCP ランチャーは tools/launchers/ に配置します。

| ファイル・場所 | 用途 |
|---|---|
| `sael.py` | CLI の互換起動口。実装は `src/sael/cli/main.py` |
| `serve.py` | ビューワーの互換起動口。実装は `src/sael/server/` と `src/sael/cli/` |
| `tools/launchers/sael_mcp.py` | MCP の互換起動口。実装は `src/sael/integration/mcp.py` |
| `setup.py` | パッケージ配布設定の補助。ビルド処理は `src/sael/build_resources.py` |
| `compat/python/` | 旧トップレベル名の互換モジュール。新規実装は置かない |
| `src/sael/` / `tools/` / `tests/` | 製品実装 / 開発用ツール / テスト |

インストール後は `sael`、`sael-serve`、`sael-mcp` も利用できます。
旧名の import については [互換モジュールの説明](compat/README.md) を参照してください。

| 場所 | 内容 |
|---|---|
| `src/sael/` | CLI(`cli`)、サーバー(`server`)、MCP(`integration`)。`sael.py`/`serve.py`/`tools/launchers/sael_mcp.py` は互換ランチャー。旧モジュール互換は `compat/python/` |
| `viewer/{app,components,features,rendering,state,workers,services,styles}/` | ビューワー。旧フラットURLも配信 |
| `contracts/{schemas,api,db}/` | 機械可読契約 |
| `tests/reference/`, `tests/contract/candidates/` | 参照オラクルと候補シナリオ試験 |
| `management/` | 要求・実装・検証の進捗台帳(生成物) |
| `inventory/` | 移設台帳と旧新パス記録。手順は [移行ガイド](inventory/MIGRATION-GUIDE.md) |
| `specifications/` | [機能別仕様索引](specifications/INDEX.md)。旧 `docs/` パスは互換用に維持 |

全体回帰: `python tools/regression_suite.py --report regression.json`。CIは `.github/workflows/regression.yml`(ubuntu/windows)。前提が無い工程は `not-run` と理由を記録し、合格とは扱わない。
レポートには基準 SHA、HEAD、追跡済み差分を記録する。対象を絞る場合は `--stage ID`、基準を指定する場合は `--baseline SHA` を使用する。移行手順と限定実行結果は [移行ガイド](inventory/MIGRATION-GUIDE.md) を参照する。

## GUIプロトタイプ

[デザイン方針と組合せ検証HTML](docs/mockups/README.md) — 発光なしのUIと決定表・動作組合せの設計参考。製品実装ではない。

## 方針

- 元の仕様書・RTL・検証コードを維持し、別管理の型付きトレース情報で関連付ける。
- 関連付けの有無と機能的な正しさ、実行結果を別軸で管理する。
- AIの推定は候補に留め、人によるレビューと決定論的チェックを分ける。
- 既存の回路図・タイミングチャートツールとは共通IDで連携する。置き換えない。
- [AEL](https://ael.sh/) の設計意図とコードを結び付ける考え方を参考にする独立設計案。現時点で本家との互換・派生関係を主張しない。

CLI仮称: `sael`。実装言語、ライセンス、AEL互換性の最終判断は別途レビューする。

## 実装準備
[残作業台帳](docs/implementation-readiness-backlog.md) — 55件。全仕様逐条レビューと実装・試験は未完了。

## v0.18 組合せ検証詳細設計
[API・永続化詳細](specifications/combination-analysis/combination-api-detail.md) / [FIFO決定表oracle](tests/contracts/fifo-decision-oracle.json)。33〜36を詳細化。正式契約レビューと実行試験は未完了。

## v0.19 解析基盤詳細設計
89〜92を詳細化。[解析試験契約](tests/contracts/analysis-engine-cases.json) と [幅違いinstance fixture](examples/analysis_fixture/README.md) を追加。M3拡張のレビュー案。実装・実行未済。

## v0.20 AIハーネス詳細設計
79〜88の処理契約、分業、生成・同値判定・網羅性・評価を詳細化。[共通プロンプト契約](specifications/ai-harness/ai-harness-prompt-contract.md) / [AIハーネス試験契約](tests/contracts/ai-harness-cases.json)。M4設計案、実行未済。

## v0.21 GUI・ビューワー詳細設計
67〜78の画面、操作、状態、データ型、異常処理を詳細化。[GUI横断実装契約](specifications/workbench/workbench-ui-implementation-detail.md) / [操作試験契約](tests/contracts/workbench-detail-cases.json)。既存MVPと後続を分離。実ブラウザ試験未実施。

## v0.22 半導体固有仕様詳細設計
37〜54を詳細化。[横断実装契約](specifications/hardware/hardware-domain-integration-detail.md) / [受入契約前半45件](tests/contracts/hardware-domain-detail-part1.json) / [後半45件](tests/contracts/hardware-domain-detail-part2.json)。後続拡張案、実装・試験未実施。

## v0.23 検証環境詳細設計
55〜66を詳細化。[検証環境横断実装契約](specifications/verification/verification-evidence-integration-detail.md) / [受入72項目](tests/contracts/verification-domain-detail-cases.json) / [固定期待値10件](tests/contracts/verification-evidence-oracles.json)。実装・実行未済。

## v0.24 EDA・運用・統合受入 詳細設計
93〜100を詳細化。追加詳細化対象33〜100の68文書の詳細設計を登録済み。[システム受入56項目](tests/contracts/system-integration-detail-cases.json) / [固定期待値10件](tests/contracts/system-integration-oracles.json) / [次段階・横断レビュー計画](docs/specification-cross-review-plan.md)。仕様確定、正式契約、実装、実試験は未完了。

## v0.25 横断レビュー第1回
[指摘・対応15件](docs/specification-cross-review-round1.md) / [100文書の棚卸し台帳](tests/contracts/specification-review-inventory.json)。重点整合を修正、正式機械契約と全節レビューは未完了。

## v0.26 組合せ検証の機械可読契約
[詳細データ契約](specifications/combination-analysis/combination-record-contract.md) / [追加6 kindの候補Schema](contracts/schemas/combination-record-candidate.schema.json) / [形式試験21件](tests/contracts/combination-schema-cases.json) / [意味試験20件](tests/contracts/combination-semantic-cases.json)。既存schema v1は非変更、試験未実行、正式統合は未完了。

## v0.27 API・永続化詳細
[詳細契約](specifications/combination-analysis/combination-api-storage-contract.md) / [OpenAPI候補](contracts/api/combination-openapi-candidate.json) / [派生索引](contracts/db/combination-index-candidate.sql) / [作業DB](contracts/db/combination-work-state-candidate.sql) / [受入29件](tests/contracts/combination-api-storage-cases.json)。既存正式契約は非変更。実装未済。

## v0.28 カタログ・同一性・承認遷移
[手動カタログ](specifications/combination-analysis/combination-catalog-contract.md) / [同一性・承認遷移](specifications/combination-analysis/combination-identity-review-contract.md) / [追加意味試験28件](tests/contracts/combination-identity-review-cases.json)。追加Schema候補10 kind、形式検査31件、OpenAPI候補27 path。正式統合・試験未実施。

## v0.29 正規化参照実装
[固定vector 11件](tests/contracts/combination-identity-vectors.json) / [参照実装](tests/contracts/reference/combination_identity.mjs) / [Node runner](tests/contracts/check_combination_identity.mjs)。canonical比較11件成功、固定2 hashを別計算。製品Core/正式統合・実行試験は未済。

## v0.30 評価Digest・変更影響
[詳細契約](specifications/combination-analysis/combination-digest-impact-contract.md) / [受入30件](tests/contracts/combination-digest-impact-cases.json)。 意味射影、依存閉包、評価・承認・証跡の分離、失効条件を定義。候補契約であり正式統合・実行試験は未済。

## v0.31 検証義務抽出・網羅性台帳
[詳細仕様](specifications/verification/verification-obligation-discovery-contract.md) / [受入32件](tests/contracts/verification-discovery-cases.json)。 原文棚卸し、17観点ID、条件分割、永続キュー、独立レビュー、分母と完了ゲートを定義。候補契約、正式統合・試験未済。

## v0.32 条件分割・高次探索
[詳細契約](specifications/combination-analysis/condition-partition-exploration-contract.md)。整数区間、骨格、transaction同一性、枝刈り、FIFO例を追加。参照計算10ベクタ照合成功、Node runner全体・意味試験26件は未実行。正式統合未済。

## v0.33 パタン削減・検出能力
[詳細契約](specifications/verification/verification-pattern-reduction-contract.md)。義務対応を保持する削減、故障注入、品質指標を追加。参照計算5件照合済み、Node runner全体と意味試験24件は未実行。正式統合未済。

## v0.34 IP別Oracle
[詳細契約](specifications/verification/ip-independent-oracle-contract.md)。5 IP原文照合、33シナリオ候補。実行・独立gold承認・正式統合未済。

## v0.36 FIFO Oracle
[イベント実行契約](specifications/verification/oracle-event-execution-contract.md)・[固定系列](tests/contracts/fifo-oracle-sequences.json)。候補schema、参照runner、Full/Wrap/Reset系列追加。実RTL試験未済。

## v0.37 非同期FIFO Oracle
[詳細契約](specifications/verification/async-fifo-event-oracle-contract.md)・[固定系列](tests/contracts/async-fifo-event-vectors.json)。条件付き参照計算のみ、実RTL未済。

## v0.40 追加描画高速化
[詳細仕様](specifications/workbench/rendering-advanced-optimization-contract.md)。候補仕様・未実測。

## v0.90 プロジェクト固有設計ルール
[詳細契約（EXT-109）](specifications/architecture/project-design-rule-contract.md) / [固定受入ケース12件](tests/contracts/project-rule-acceptance-vectors.json)。適用範囲・版・override・waiver と、検証結果の根拠を分離。候補仕様。製品実装、ブラウザ・SV/EDA受入は未実施。

## v0.91 拡張仕様の候補登録完了
[自動整合監査（EXT-155）](specifications/analysis-engine/continuous-consistency-audit-contract.md) / [固定受入ベクタ12件](tests/contracts/continuous-consistency-audit-vectors.json)。[拡張ロードマップ](tests/contracts/extended-specification-roadmap.json)の60項目すべてに候補仕様を登録。要求承認・正式 schema/API/DDL・実装や実機能の受入は未完了。[横断レビュー計画](docs/specification-cross-review-plan.md)・[実装準備台帳](docs/implementation-readiness-backlog.md)で別管理する。

## v0.92 M2正式化の準備
[組合せ検証の統合レビュー候補](specifications/combination-analysis/m2-combination-integration-review.md) / [既存受入36項目の段階対応](tests/contracts/m2-combination-acceptance-map.json) / [基準blob台帳](tests/contracts/specification-review-inventory-v092.json)。候補APIの件数表記を現行ファイルと整合。正式承認・全節レビュー・製品実装は未完了。

## v0.93 M2 型・状態・保存先
[統合候補](specifications/data-model/m2-type-state-storage-contract.md) / [型・保存先対応表](tests/contracts/m2-contract-ownership-map.json) / [境界ケース12件](tests/contracts/m2-contract-boundary-vectors.json)。既存の正本・派生表示・永続作業DBの境界を整理。正式移行は未承認。

## v0.94 M2 共通受付・公開復旧
[詳細契約](specifications/data-model/m2-request-publication-contract.md)。共通requestId受付、世代公開、障害復旧、型境界を具体化。受入20件は未実行、正式移行は未承認。

## v0.95 M2 型付き参照・DB制約
[詳細契約](specifications/data-model/m2-typed-reference-storage-contract.md) / [派生索引置換候補](contracts/db/combination-index-typed-candidate.sql) / [作業DB置換候補](contracts/db/combination-work-scope-candidate.sql) / [SQLite対照試験](tests/contracts/check_m2_typed_storage.py)。隔離DBで17試験成功。正式移行・製品Core/APIの受入は未完了。

## v0.96 M2 共通エラー・診断・異常時表示
[詳細契約](specifications/workbench/m2-error-diagnostic-ui-contract.md) / [エラーカタログ](tests/contracts/m2-error-catalog.json) / [固定ベクタ](tests/contracts/m2-error-ui-vectors.json) / [参照検査](tests/contracts/check_m2_error_ui.py)。22分類・11画面状態・486操作/code整合を参照計算で確認。正式API変更・製品受入は未完了。

## v0.97 M2 移行・互換性・障害復旧
[詳細契約](specifications/data-model/m2-migration-compatibility-recovery-contract.md) / [隔離移行リハーサル](tests/contracts/check_m2_migration_rehearsal.py)。ファイル型SQLiteで14試験成功（WAL backup、途中停止、単一DB rollback含む）。正式移行・複数DB公開・実環境耐久性は未検証。

## v0.98 M2 検証結果・証跡・承認統合
[詳細契約](specifications/verification/m2-evidence-approval-integration-contract.md) / [固定対照13件](tests/contracts/m2-evidence-approval-vectors.json)。合成集約の参照計算13/13一致。実証跡の適格性、承認検査、製品Core・GUI・正式移行は未検証。

[共通受付レジストリDDL候補](specifications/proposals/m2-request-registry-ddl-candidate.md)：SQLite単体対照を追加。正式採用と複数DB/OS復旧の実証は未完了。

## v0.99〜0.99d 実装準備・横断監査
[準備ゲート](docs/implementation-readiness-gate.md) / [要求・受入台帳](specifications/traceability/readiness-trace-matrix.md) / [詳細義務候補](specifications/acceptance/readiness-detail-obligations.md) / [共通受付DDL候補](specifications/proposals/m2-request-registry-ddl-candidate.md) / [静的監査・正式化差分](specifications/analysis-engine/cross-contract-static-audit.md)。v0.99dは基準205本文のblob一致、362ローカルリンク・769内部ref未解決0、旧13 pathと候補35定義一致、検査器9試験成功。正式化判断候補7件（P0 6/P1 1）。製品実装・全仕様意味監査・正式承認は未完了。v1.00凍結不可。

## 自動仕様整備（2026-12-17）の引き渡し
[確認済みの成果・未達ゲート・先行作業](docs/specification-closeout-20261217.md)。候補試験と製品受入を区別し、正式凍結は未承認のまま。

## v0.99e 契約試験実行・証跡管理
[詳細仕様](docs/contract-test-execution-evidence.md) / [runner台帳](tests/readiness/contract-runner-inventory-v099e.json)。基準114ファイル、20 runnerを登録。受入候補16件、今回のrunner実行0本。依存閉包・個別受入対応・正式凍結は未完了。

## v0.99f 契約試験ハーネス・CI統合
[詳細仕様](specifications/verification/contract-test-harness-ci-contract.md) / [実行計画候補](tests/readiness/contract-runner-plan-v099f.json)。20 runnerの基準blob照合、直接入力33辺のtree照合。受入候補18件未実行。間接依存・実行・CI導入・正式受入は未完了。

## v0.99g ハーネス事前検査参照実装
[詳細仕様](specifications/verification/contract-harness-preflight-reference.md) / [参照コード](tests/readiness/run_contract_preflight.py) / [単体試験](tests/readiness/test_contract_preflight.py)。直接入力のblob検査候補。今回の単体試験・20 runner実行は未実施。隔離実行・独立判定・CI・正式受入は未完了。

## v0.99h 隔離実行・証跡公開
[詳細仕様](specifications/verification/contract-harness-isolated-execution-contract.md)。受入候補16件、未実行。 正式採用・製品受入は未完了。

## v0.99i 実行計画・依存閉包検査
[詳細仕様](specifications/verification/contract-runner-plan-validation-contract.md)。[候補Schema](contracts/schemas/contract-runner-plan-candidate.schema.json)、受入候補20件、未実行。 正式採用・製品受入は未完了。

## v0.99j 実行証跡Manifest
[詳細仕様](specifications/verification/contract-execution-manifest-contract.md)。[候補Schema](contracts/schemas/contract-execution-manifest-candidate.schema.json)、受入候補20件、未実行。 正式採用・製品受入は未完了。

## v0.99k 独立Oracle・期待値比較
[詳細仕様](specifications/verification/contract-independent-oracle-comparison.md)。比較演算子17種、試験目標120件。固定vector・Schema・実装・実行未済。 正式採用・製品受入は未完了。

## v0.99k.1 ビット比較詳細
[詳細契約](specifications/verification/contract-oracle-bit-comparison-detail.md)、[固定vector 24件](tests/readiness/oracle-comparison-vectors-v099k.json)。候補・未実行。

## v0.99k.2 数値演算・許容誤差比較
[詳細契約](specifications/verification/contract-oracle-numeric-comparison-detail.md)、[固定vector 16件](tests/readiness/oracle-numeric-vectors-v099k2.json)。候補・未実行。

## Workbench GUI改善 UX-R2
[作業目的中心の再設計仕様](specifications/workbench/workbench-task-centered-redesign-v1.md)。5作業モード、関連線、右/下dock、状態復元、受入候補22件。正式採用・製品実装・試験未済。

## Workbench GUI改善 UX-R3
[操作グループ・メニュー・リボン詳細仕様](specifications/workbench/workbench-command-grouping-ribbon-contract.md)。コマンド共通登録、作業別グループ、overflow、受入候補18件。正式採用・実装・試験未済。

## v0.99k.3 クロック・非同期時系列比較
[詳細契約](specifications/verification/contract-oracle-clock-temporal-detail.md) / [固定vector 20件](tests/readiness/oracle-temporal-vectors-v099k3.json)。候補・未実行、正式契約未変更。

## STR-01 仕様・RTL連携の再重点化
[意味単位トレーサビリティ詳細契約](specifications/traceability/spec-rtl-semantic-trace-contract.md)。仕様分解、RTL構文範囲、多対多関連、候補探索、変更追跡、GUI、受入候補20件。正式採用・実装・試験未済。

## STR-02 仕様文章分解・意味IR
[詳細契約](specifications/data-model/spec-semantic-ir-contract.md)。条件式AST、効果、時点、例外、優先順位、原文位置、未定義診断、受入候補20件。候補・未実装・未実行。

## STR-03 RTL構文・信号依存関係解析
[詳細契約](specifications/hardware/rtl-semantic-dependency-index-contract.md)。依存IR、制御・時間、階層、双方向slice、索引、GUI、受入候補24件。候補・未実装・未実行。

## STR-04 仕様・RTL関連候補探索とランキング
[詳細契約](specifications/traceability/spec-rtl-candidate-search-ranking-contract.md)。多経路検索、用語対応、順位、複数箇所bundle、AI任意連携、精度評価、受入候補24件。候補・未実装・未実行。

## STR-05 手動・AI関連付けレビュー
[詳細契約](specifications/ai-harness/spec-rtl-link-review-ai-exchange-contract.md)。手動承認、サブスクリプションAI交換、取込検証、競合、GUI、受入候補24件。候補・未実装・未実行。

## STR-06 仕様・RTL変更追跡と影響解析
[詳細契約](specifications/traceability/spec-rtl-change-tracking-impact-contract.md)。変更分類、再アンカー、分割統合、旧新依存探索、承認鮮度、GUI、受入候補24件。候補・未実装・未実行。

## STR-07 仕様・RTL関連付け精度評価
[詳細契約](specifications/traceability/spec-rtl-trace-benchmark-contract.md)。独立gold、評価分割、span/role一致、精度指標、負例・変更版、比較実験、受入候補26件。暫定目標・fixture/gold/runner未作成・未実行。

## STR-08 仕様・RTL連携統合実装契約
[詳細契約](specifications/integration/spec-rtl-integration-implementation-contract.md)。既存API/DB互換、追加データモデル/API候補、公開処理、GUI、性能、実装順、受入候補26件。STR-01〜08候補文書登録済み。正式採用・実装・試験は未完。

## STR-09 既存仕様との整合レビュー
[差分・採否台帳](specifications/hardware/spec-rtl-cross-contract-review.md)。取得済み条項の差分15件、固定対照候補18件。既存契約優先、採否未承認、全節突合・試験未済。

## STR-10 機械可読Schema候補
[詳細契約](specifications/hardware/spec-rtl-machine-readable-schema-contract.md) / [6型候補Schema](contracts/schemas/semantic-trace-candidate.schema.json) / [固定形式vector8件](tests/contracts/semantic-trace-schema-vectors.json)。限定初稿、意味試験候補16件、未実行・正式統合未済。

## STR-11 OpenAPI候補
[詳細契約](specifications/hardware/spec-rtl-openapi-contract.md) / [OpenAPI 10 path候補](contracts/api/semantic-trace-openapi-candidate.json)。受入候補20件、限定初稿、validator未実行、正式統合未済。

## STR-12 SQLite派生索引候補
[詳細契約](specifications/hardware/spec-rtl-sqlite-storage-contract.md) / [DDL候補](contracts/db/semantic-trace-index-candidate.sql)。10 table、6 index、受入候補26件。部分DDL、SQLite実行未済、正式統合未済。

## STR-13 同期FIFO固定関連評価
[詳細契約](specifications/hardware/spec-rtl-sync-fifo-fixture-contract.md) / [固定候補9件](tests/contracts/sync-fifo-semantic-trace-vectors.json)。実原文引用・blob・byte位置固定、独立gold・実行試験未済。

## 同期FIFOの比較ビューを試す（DEMO）

複数プロジェクトを切り替える場合は、起動時に開くことを許可するルートを登録する。

```powershell
python sael.py --project C:\work\project-a serve --no-open --project-to-open C:\work\project-b
```

「ファイル」→「プロジェクト」から登録済みルートを選択できる。各プロジェクトは別の
loopback ポートとセッションで動作する。追加プロジェクトでは外部モデル送信を無効にする。
切替先のサーバーは親プロセスの終了時に停止する。追加登録は起動時に繰り返し指定できる。

リポジトリのルートで `python serve.py` を実行し、Chrome または Edge で [ローカルの比較ビュー](http://127.0.0.1:8765/) を開く。Python 3.10 以上を使用し、初回は `python -m pip install -r requirements.txt` で依存を導入する。停止は端末で Ctrl+C。

`python serve.py --port 9000 --project <project-root> --profile <profile-id>` で起動先を指定できる。直接起動はブラウザを自動起動しない。共通の起動オプションは `python serve.py --help` で確認する。

1. 左の「Full受付禁止」（REQ-FIFO-003-A）を選び、「候補を表示・追従」を押す。中央で `wr_accept` の代入式、右で検証パターンの刺激と期待値を確認する。
2. 左の「原文」で仕様書の該当箇所を開く。右の「SVA ↗ L17」から対応するアサーションに移動する。
3. 「RTL 固定」を押し、別の要求を選んでも中央の表示が維持されることを確認する。行番号が色付きのコード行からは関連要求を逆引きできる。

4. 「検証表」で義務と期待値の対応を確認する。要求IDをクリックすると比較画面に戻る。
5. RTLの式をドラッグ選択し「関連付け」を開く。選択範囲と対応する要求がプレビューされる。保存には理由と確認が必要。保存したい場合は評価データを作業用にコピーしてから開く。

[同期FIFOの評価用データ](examples/sync_fifo/) は未承認の草案。仕様・RTLは読み取り専用。提案・レビューは対象プロジェクトの `.sael` に追記される。シミュレータは起動しない。

[起動・大容量処理の設計と測定方法](specifications/workbench/34-workbench-runtime.md) に CLI、保存先、制限を記載。

[MVP 必須要件の確認表](specifications/acceptance/37-mvp-readiness.md) に実装箇所と受入確認の残事項を記載。

[同期FIFOの実RTLシミュレーション](specifications/verification/36-fifo-simulation.md) で、Verilatorによる実行と証跡の取り込みを再現できる。

AIによる仕様要求抽出、RTLリンク・検証パタン候補生成、checkpointと検証コードのTrace候補、RTLリンク独立反証、snapshot差分の影響レビューは任意機能。`provider-config.example.json` を複製してモデル設定を行い、APIキーは設定ファイルへ書かず環境変数に入れる。設定例では大規模RTLなどの文脈量が1 MiBを超えるタスクをAstraへ割り当てる。独立した検証パタン候補と通常サイズのタスクは、slice単位で入力上限に収まる仕事を別モデルへ優先委譲する。大きいsliceだけAstraに残し、全タスクを一方のモデルへ寄せない。すべてbounded sliceの引用をsnapshotの原文と照合する。候補保存やレビュー操作はWorkbenchで人が確認した場合に限り未承認draftとして保存する。独立レビューと変更影響レビューは助言のみで、承認や検証実行へ変換しない。外部モデルへ設計データを送る場合は、CLIで `--allow-external-send` とタスク単位の送信許可が必要。ルーターの容量上限はバイト単位で、実モデルのtoken上限に合わせて調整する。詳細は [AIハーネス仕様](specifications/ai-harness/14-ai-harness.md)。

標準依存にはSystemVerilogのAST解析用pyslangを含む。RTLを8 MiB超のファイルで使う場合も、module等の単位ごとに分割して解析する。

## 開発者向け

Python 実装は `src/sael/`、互換モジュールは `compat/python/`、開発ツールは `tools/`、テストは `tests/` にあります。[アーキテクチャ](specifications/architecture/04-architecture.md)と[機能別仕様索引](specifications/INDEX.md)を参照してください。
