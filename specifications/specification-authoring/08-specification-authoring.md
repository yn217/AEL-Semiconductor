# 08 仕様書取り込み・仕様記述・変更管理 v0.2

02のデータモデルを仕様作成と既存IPへの導入に具体化する。MVPはMarkdown+構造化YAML。PDF/DOCXは読み取り専用の原文アダプターを使用する。

## PDF・DOCX の取り込み

```powershell
python document_source.py --project examples/sync_fifo specs/input.pdf specs/input-extracted.md
python document_source.py --project examples/sync_fifo specs/input.pdf specs/input-extracted.md --apply-plan <planDigest>
```

最初のコマンドはプレビュー。適用時は返されたダイジェストを指定する。新規MarkdownとArtifact sidecarを作成し、原本のハッシュ、PDFページまたはDOCX本文段落と抽出行の対応を記録する。比較ビューの見出しに原本位置を表示する。原本変更時は関連箇所を要レビューとする。要求IDと受入条件は別途人が登録する。

PDFの表・段組み・図の読み順は抽出結果を確認する。画像のみのPDFはOCR未対応。DOCXのヘッダー、脚注、図形内の文字とページ番号は未対応。原本64 MiB、抽出16 MiBを上限とする。

## 1. 2つの利用方法
A: 既存仕様の原文を正本にして取り込み、要求範囲とIDをsidecarへ登録。AI抽出は候補とし原文を変更しない。
B: 新規IPは構造化要求を正本にしてMarkdown/HTMLの仕様書を生成。生成文書を手編集した場合は差分として検出し、双方向の自動上書きはしない。
プロジェクト/文書ごとに authority=source_document / structured を明示。混在可能だが同一要求の正本は1つ。移行はレビュー付き。原文の説明と規範要求を別区分として保持する。

## 2. 仕様の分類
|種別|記述内容|例|
|---|---|---|
|Requirement|外部から見た契約|full時にwriteを受理しない|
|Invariant|常に満たす性質と例外|occupancyは0..DEPTH|
|Operation|イベント、前提、状態更新、出力|write受理、read受理、reset|
|Interface|信号、方向、幅、時点、protocol|wr_en、full、ready/valid|
|Constraint|性能・面積・電力・クロック・構成|Fmax、最大 outstanding|
|Assumption|外部環境に対する仮定|入力信号はクロックに同期|
|Decision|採否と理由|fullでの同時writeを不受理|
|Informative|説明、背景、図|内部構成の説明|
|TBD|未定義事項|reset解除後の最初の応答|
MVP実装型は02のMVP範囲に限定し、上記の詳細型は拡張契約。Informativeは検証要求の分母に含めない。TBDを黙って補完しない。

## 3. 原文分解と要求の粒度
1要求は独立して真偽または適否を判断できる内容とする。複合文は親要求と下位要求へ分けるが元の原文範囲を保持。仕様の表は行/セルとヘッダの意味を保持。例外、適用条件、注記、図を別アンカーで関連付ける。文章の改行だけで別要求に分割しない。
例:「Full時はwrite不受理、未受理時にデータ・pointerを保持」を受付条件、状態更新条件、データ保持条件に分解する。Full同時readでoccupancy減少する可能性を消さない。
IDはREQ-FIFO-003-A等を明示登録。節番号や文書名、行番号を恒久IDにしない。ID発行・削除は履歴を持つ。親子要求の二重計上を避けるため verificationScope=leaf/composite/informative、集計は既定leaf、親はロールアップ。

## 4. 仕様レコード例
以下は提案schemaの例。実ファイルは実装段階でJSON Schemaで検証する。
```yaml
schemaVersion: 1
id: REQ-FIFO-003-A
kind: Requirement
title: Full時の書込受付禁止
revision: 1
lifecycle: draft
owner: fifo-design
authority: source_document
sourceAnchors: [ANC-SPEC-003-A]
parent: REQ-FIFO-003
verificationScope: leaf
statement: "reset解除中、fullが1の場合はwriteを受理しない"
applicability:
  profiles: [default]
  condition: "all supported FIFO depths"
requiredRelations: [implemented_by, verified_by]
acceptance:
  - id: AC-FIFO-003-A-01
    condition: "rst_n && full && wr_en"
    expected: "wr_accept == 0"
    timing: "same sampled cycle"
    observables: [wr_accept]
    exceptions: []
```
condition/expectedは初期は明示的な自然言語または文字列式（自動評価しない）。実行可能なDSLを後続導入する際は型・単位・4-state論理・サンプリングを定義し、自然言語と区別する。

## 5. Import Wizard
WB-01から既存Git worktreeを選択。設定ファイル、RTL/仕様/検証のroot、ignore、profileを設定し、プレビューで対象と除外を表示。変更なしの索引モードから開始可能。
Markdown解析→章/段落/表の抽出→既存ID照合→要求候補一覧→ユーザー選択で採番→sidecar diff→保存。AI未使用時も手動選択でIDを登録できる。変更前に生成ファイル一覧と上書き有無を表示。書込先はプロジェクトの.sael以下。正本を変更する操作は別承認。
再取込時はID/アンカー/内容hash照合。移動・同一内容は位置更新、文言変更はstale、削除はmissing、分割/統合は新旧IDの関係候補を提示。既存承認は自動引継ぎしない。

## 6. 仕様のレビュー
原文範囲、要求文、例外、受入条件、適用profileを左右で表示。承認時に内容hash・reviewer・日時を記録。修正案はdraftで作成し原文差分と関連するRTL/パタンを確認。ID同一のまま意味が変化した場合はrevision増加、過去版保持。IDの再利用は禁止。
レビュー観点: 曖昧語、否定/例外、条件範囲、単位、時点、境界値、同時イベント、リセット、初期化、エラー、未定義動作、他要求との矛盾。機械で確認できる形式不足と、AIが推定した意味矛盾を別診断にする。意味矛盾候補は人の判断が必要。

## 7. 生成文書
構造化正本から生成する場合は章構成、要求ID、規範文、条件表、信号表、図/タイミング参照、設計判断、検証参照を含める。生成時のsnapshotとschema versionを記録。生成順は章順・order・ID。生成物の差分を再現可能にする。外部図未登録時はplaceholderと未登録状態、架空図を作らない。

## 8. 受入基準
SP-AT-01: Markdown原文の文・表行を選択して要求化し、RTLリンクへ移動可能。
SP-AT-02: 説明文と規範要求、親とleaf、TBDが区別され、分母が正確。
SP-AT-03: 章の移動でID維持、文言変更で影響候補が出る。分割/統合は無断再承認しない。
SP-AT-04: Import dry-runで既存ソースのhash不変。重複IDや矛盾を報告。
SP-AT-05: 原文と構造化要求の不一致を可視化。どちらかを黙って書き換えない。

## 実装済みの Markdown 追加取り込み

Workbench の「プロジェクト」→「仕様書を追加」で、設定済み specs ルート内のファイルを指定する。REQ-ID 見出し直後の段落を読み、ID・原文範囲・新規/一致/変更/競合と追加予定をプレビューする。確認後、草案とアンカーを sidecar にまとめて保存する。既存要求の変更や承認は自動適用しない。分割・統合は人が確認する。

CLI でも同じ操作が可能。

```powershell
python sael.py --project <project> --format json import-spec --file specs/interface.md
python sael.py --project <project> import-spec --file specs/interface.md --apply <planDigest>
```

`--file` は複数指定できる。計画の digest は原文ハッシュとスナップショットを含む。保存前に再照合する。既存の原文は変更しない。見出しのない要求は原文選択から手動登録する。回帰試験は `python tests/test_spec_import.py` と `python tests/viewer_spec_import.py`。

同一ユーザーの CLI と Workbench による仕様取り込み、Workbench の要求・関連付け・パタン・レビュー保存は、プロジェクト別の OS ロックで直列化する。競合時は再読込して計画を作り直す。ロックはプロセス終了時に解放される。外部ツールによる正本の直接編集やライブラリの直接呼び出しはロック対象外で、検出には版照合を用いる。
