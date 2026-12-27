# 21 Workbenchコンポーネント・画面実装契約 v0.4

03/07のデザインと操作を実装単位に落とす。React/TypeScript/Monacoは暫定採用候補。状態は共通ストアまたは同等の仕組みで一元化し、表示コンポーネント内に判定を複製しない。

## 1. コンポーネント境界
|コンポーネント|責務|主要入力/出力|
|---|---|---|
|AppShell|上部バー、ナビ、本文、ステータス|project, snapshot, profile, route|
|ProjectContextBar|IP・版・構成・索引状態|context / onChangeContext|
|Navigator|仕様/階層/ファイル/検証/ブックマーク|tree, selection / onSelect|
|CompareWorkspace|左右比率、交換、最大化、Follow|pane state / layout events|
|PaneHeader|タブ、ピン、成果物種別、パンくず|tabs / open, close, pin, swap|
|SpecDocumentView|原文の描画・範囲強調|artifact, sourceMap, anchors / selectSpan|
|SourceCodeView|全文コード、syntax、gutter、範囲強調|artifact, source, spans / selectSpan|
|PatternView|パタン表と期待詳細|patterns, selection / selectField|
|EvidenceView|実行状態、checkpoint、ログ|run, result / selectEvidence|
|TraceBar|関連種別件数、現在の箇所、次/前|links, selectedAnchor / reveal|
|TraceMatrix|要求・関係・状態の一覧|rows, filters / openComparison|
|ReviewDrawer|候補の理由、差分、承認/却下|proposal, digest / submitReview|
|StatusBar|現行版、解析/証跡状態、診断|diagnostics, freshness|
|ImportWizard|原文取り込みのプレビュー|mapping, draft / confirm|
コンポーネントのpropsはAPI型と表示型を分離し、表示用の状態変換はテスト可能なselectorへ。実APIへの置換で画面を作り直さない。

## 2. 共通Viewer interface
Viewerは次の機能を持つ（非対応はcapabilitiesで宣言）。
- open(artifactId, snapshotId, profileId)
- reveal(spanOrField, options): 画面内なら位置を維持、画面外なら最小移動
- setHighlights(primary, secondary, search): 強調の意味を区別
- getViewState / restoreViewState: スクロール・カーソル・折り畳み
- onUserSelection: artifactId, span/fieldId, selectionToken
- getCapabilities: rangeSelection, preciseHighlight, semanticJump, nativeLayout 等
programmatic revealをuserSelectionとして通知しない。すべての選択はsnapshotとprofile付き。非対応viewerも原文を開ける場合は閲覧し、細粒度アンカーを捏造しない。

## 3. レイアウトと表示優先度
画面例: 1920×1080でnavigator 240px、左737px程度、右900px程度（境界幅で微調整）。1280×720ではナビを折り畳み、左右を各360px以上確保。ナビを常設して本文を狭めない。画面上部のコンテキスト、タブ、関連バーを固定し、原文本文・コード本文だけスクロール。
既定比較画面は下部ドロワーを閉じる。ステータス表示は一行。必要時にレビュー/証跡ドロワーを開くが、左右比較を置換しない。マトリクスと検証計画は専用画面。通常の比較画面を大量のKPIで占有しない。
テーマ色は03に従う。コード構文色とトレース背景が干渉しないこと。本文の精密範囲、gutter番号、関係種別を合わせて表示。色のみで状態を識別させない。モックアップにある仮の実績や矛盾したRTLをfixtureとして転用しない。

## 4. UI状態管理
- ContextStore: project/snapshot/profile、旧版・部分索引フラグ。
- WorkspaceStore: pane/tabs、比率、履歴、active pane、Follow、pin。
- SelectionStore: token、origin、entity/field/anchor、primary/secondary。
- DataCache: snapshot/profile/resource/keyで分離。pending/error/partial/ready。
- ReviewDraftStore: expected snapshot/digest、範囲、role、理由、dirty state。
UIは最新tokenの応答のみを採用。context変更時に進行中リクエストを取消または結果破棄。戻る/進むでタブと表示位置を復元。保存されるUI個人設定はプロジェクト別、索引や正本には混ぜない。

## 5. 実画面の品質判定
次の7画面をM2のレビューセットとする。仕様×RTL、仕様×パタン、RTL×SVA、パタン×テスト、マトリクス、候補レビュー、欠落/旧版/FAIL。各画面は実操作の到達結果を1920×1080ライト/ダークで保存。1280×720、2560×1440、125%/150%でも確認。
UIテストはスクリーンショットだけでなくDOM/ARIA、選択ID、実際のsource range、左右スクロール位置、フィルタ、版、キーボードで確認。性能測定時は実際のfixture/APIを使用し、表示遅延を隠すためにfixtureを小さくしない。
禁止: 仕様をカードのみ表示、ハイライト位置のハードコード、関連箇所数の固定値、テスト専用の架空PASS、画像をUIとして貼り付ける、リンクがないときの適当なジャンプ。

## 6. 後続AI判断パネル
[AI判断・レビュー Workbench契約](../ai-harness/ai-review-workbench-contract.md) に従う。右ドック・下ドック・最大化・非表示を切替可能。下配置は比較領域全幅を使用し、上部の左右比較または3ペインを維持する。配置変更で選択、質問draft、回答、ピン、スクロールを失わない。既存MVPの優先順位は維持する。
