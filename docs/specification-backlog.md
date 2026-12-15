# 仕様書拡充計画 v0.15

01〜40は既存、41〜88は初稿登録、89〜100は未作成の詳細化候補。文書数は完成率ではない。既存仕様との重複を整理し、型・API・fixture・受入を具体化してから実装する。

| No. | 文書 | 状態 |
|---|---|---|
| 41 | [FSM・状態遷移](41-fsm-contract.md) | 初稿 |
| 42 | [メモリ・SRAM](42-memory-contract.md) | 初稿 |
| 43 | [Arbitration・Scheduling](43-arbitration-contract.md) | 初稿 |
| 44 | [Parameter・Configuration](44-configuration-contract.md) | 初稿 |
| 45 | [割込み・例外処理](45-interrupt-contract.md) | 初稿 |
| 46 | [ECC・Parity・RAS](46-ras-contract.md) | 初稿 |
| 47 | [電力ドメイン・低消費電力](47-power-contract.md) | 初稿 |
| 48 | [性能・帯域・Latency](48-performance-contract.md) | 初稿 |
| 49 | [DFT・Scan・MBIST](49-dft-contract.md) | 初稿 |
| 50 | [アドレス空間・メモリマップ](50-address-space-contract.md) | 初稿 |
| 51 | [Transaction・Ordering](51-transaction-ordering-contract.md) | 初稿 |
| 52 | [Cache Coherency・Memory Ordering](52-coherency-contract.md) | 初稿 |
| 53 | [Chiplet・Die間接続](53-chiplet-contract.md) | 初稿 |
| 54 | [SoC全体の仕様整合性](54-soc-consistency-contract.md) | 初稿 |
| 55 | [UVM環境構造](55-uvm-environment.md) | 初稿 |
| 56 | [検証パタン詳細記述](56-verification-pattern-detail.md) | 初稿 |
| 57 | [Functional Coverage](57-functional-coverage.md) | 初稿 |
| 58 | [Code Coverage](58-code-coverage.md) | 初稿 |
| 59 | [SVA・Assertion](59-sva-assertion.md) | 初稿 |
| 60 | [Formal Verification](60-formal-verification.md) | 初稿 |
| 61 | [シミュレーション波形解析](61-waveform-analysis.md) | 初稿 |
| 62 | [FAIL原因解析](62-failure-analysis.md) | 初稿 |
| 63 | [Regression管理](63-regression-management.md) | 初稿 |
| 64 | [Reference Model・Scoreboard](64-reference-model-scoreboard.md) | 初稿 |
| 65 | [検証除外・Waiver](65-verification-waiver.md) | 初稿 |
| 66 | [検証完了・Sign-off](66-verification-signoff.md) | 初稿 |
| 67 | [仕様書作成エディタ](67-spec-editor.md) | 初稿 |
| 68 | [検証パタン作成エディタ](68-pattern-editor.md) | 初稿 |
| 69 | [RTLコードビューワー詳細](69-rtl-viewer.md) | 初稿 |
| 70 | [多画面比較・同期表示](70-multi-pane.md) | 初稿 |
| 71 | [トレースグラフ](71-trace-graph.md) | 初稿 |
| 72 | [検証Coverage Dashboard](72-coverage-dashboard.md) | 初稿 |
| 73 | [FSMビジュアルエディタ](73-fsm-editor.md) | 初稿 |
| 74 | [Transactionタイムライン](74-transaction-timeline.md) | 初稿 |
| 75 | [信号・データフロー追跡](75-signal-dataflow.md) | 初稿 |
| 76 | [レビュー・コメント画面](76-review-comments.md) | 初稿 |
| 77 | [Workspace・画面レイアウト](77-workspace-layout.md) | 初稿 |
| 78 | [GUI操作・アクセシビリティ](78-accessibility.md) | 初稿 |
| 79 | [AI仕様書作成ハーネス](79-ai-spec-authoring.md) | 初稿 |
| 80 | [AI仕様書レビュー](80-ai-spec-review.md) | 初稿 |
| 81 | [AI検証項目生成](81-ai-verification-generation.md) | 初稿 |
| 82 | [検証項目の重複・同値判定](82-verification-equivalence.md) | 初稿 |
| 83 | [仕様網羅性の評価](83-spec-completeness.md) | 初稿 |
| 84 | [RTLからの仕様候補抽出](84-rtl-intent-extraction.md) | 初稿 |
| 85 | [AIエージェント分業](85-agent-orchestration.md) | 初稿 |
| 86 | [AIコンテキスト管理](86-ai-context-management.md) | 初稿 |
| 87 | [AI実行・モデル接続](87-ai-provider-adapter.md) | 初稿 |
| 88 | [AI品質評価・回帰試験](88-ai-quality-regression.md) | 初稿 |
| 89 | 半導体共通IR詳細 | 未作成 |
| 90 | 式評価・条件解析エンジン | 未作成 |
| 91 | SAT/SMT・到達性解析 | 未作成 |
| 92 | RTL Elaborated Design解析 | 未作成 |
| 93 | EDAツールAdapter | 未作成 |
| 94 | スキーマ移行・互換性 | 未作成 |
| 95 | 外部ツール連携契約 | 未作成 |
| 96 | 性能・スケーラビリティ | 未作成 |
| 97 | セキュリティ・機密情報保護 | 未作成 |
| 98 | バックアップ・障害復旧 | 未作成 |
| 99 | 総合評価用SoCプロジェクト | 未作成 |
| 100 | 製品統合仕様・最終受入基準 | 未作成 |

最終段階で全仕様の横断整合性レビューを行う。左右比較、組合せ検証を優先し、既存MVPを無断拡張しない。
