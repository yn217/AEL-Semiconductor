# 02 データモデル・トレース仕様 v0.1

## 1. 正本と格納
初期提案は YAML 1.2の安全なサブセット + JSON Schema + 正規化JSON IR。任意コード評価・外部参照を禁止。型付きKCL等は将来のフロントエンドとして検討。YAMLは重複キー拒否、ID文字列の厳格型、バージョン必須。Markdown原文と構造化仕様の双方を編集した場合は矛盾を報告する。自動抽出したIR/SQLiteは再生成可能なキャッシュであり正本ではない。

```
project/
  sael.project.yaml      # roots, build profiles, schemaVersion
  specs/                 # 既存原文
  rtl/                   # 既存RTL
  verif/                 # 既存検証環境
  .sael/
    requirements/        # 要求・原文アンカー
    model/               # 構造、動作、制約
    patterns/            # 検証パタン
    traces/              # 人/AI提案リンク
    reviews/             # 承認履歴
    evidence/            # 実行結果のメタデータ、artifact参照
  .sael-cache/           # index, normalized IR (gitignore)
```

## 2. エンティティ
全エンティティ: id (プロジェクト内一意、改名時維持、再利用禁止)、kind、title、revision、lifecycle(draft/reviewed/approved/deprecated)、owner、source anchors、description、profile scope。承認主体と日時を記録する。
|kind|追加必須情報の概要|
|---|---|
|Requirement|規範文、適用範囲、受入条件、優先度、親要求|
|Constraint / Invariant|条件、許容範囲、単位、違反時の意味|
|Component / Instance|定義ID、親階層、構成、インスタンス識別|
|Interface / Port / Signal / Net|方向、幅式、符号、protocol、domain、接続端|
|ClockDomain / ResetDomain|クロック、周期/リセット極性、関係|
|Operation / FSM / Transition|前提、トリガー、更新、観測結果、遷移条件|
|Register / Memory|幅、深さ、リセット、access、アドレス単位|
|Decision / Assumption|根拠、代替案、適用条件、再評価条件|
|VerificationPattern|前提、刺激、期待、観測点、手段、構成、観点|
|Artifact|種別、相対パス、版/内容hash、取得方法|
|EvidenceRun|後述の証跡|
|Review / Waiver|対象と版、判断、理由、主体、期限|

MVPは Requirement, Component, Artifact, VerificationPattern, EvidenceRun, Review/Waiver、構造化アンカーを実装。残りのkindは拡張予定。数値は単位付き。幅は式と評価値を区別し評価値はprofileに属する。

## 3. アンカー
```yaml
id: ANC-FIFO-WR-01
artifact: ART-FIFO-RTL
kind: sv_ast
locator:
  symbol: sync_fifo.wr_accept
  nodeKind: continuous_assignment
  normalizedFingerprint: "<generated SHA-256>"
  label: null
snapshot:
  revision: "<commit or content snapshot>"
  startLine: 42
  startColumn: 3
  endLine: 42
  endColumn: 37
```
行列は1-based、範囲末尾exclusive、列はUnicode code point。内部byte offsetとMonaco UTF-16位置を変換。元データのCRLFを保持。snapshotは表示位置キャッシュであり恒久IDではない。

|種類|解決方法|
|---|---|
|md_block|文書ID + 永続ブロックID（HTML comment可）+ 節/表行fingerprint|
|sv_ast|モジュール/クラス等の修飾名 + 構文種別 + 構文fingerprint + 任意ラベル|
|sv_instance|profile + elaborated hierarchy path + definition anchor|
|range|行範囲 + hash（弱いアンカーと明示、移動時再レビュー）|
|pattern_field|パタンID + field path + revision|
|diagram / timing|外部成果物ID + element IDs / signal IDs + cycle範囲|
|docx / pdf|文書版 + paragraph ID / page・bbox + text hash（後続）|

解決手順: 明示ID/ラベルの一意性 → 同じ構文名/種類の候補 → fingerprint一致 → 文脈候補。完全一致かつ一意のときのみ自動位置更新。構文変更・候補複数・profile不一致は要レビュー。候補のスコアを承認の代用にしない。マクロは定義位置と展開位置を区別。ファイル移動はGit履歴/内容一致で候補提示。削除・再作成でIDを勝手に付け替えない。1リンクに複数の範囲が必要ならアンカーを複数登録し順序・役割を付ける。

## 4. 関係と方向
```yaml
schemaVersion: 1
id: TR-FIFO-003-A
from: REQ-FIFO-003
relation: implemented_by
to: ART-FIFO-RTL
anchors: [ANC-FIFO-WR-01, ANC-FIFO-WPTR-01]
role: admission_and_state_update
rationale: "書き込み受付条件とポインタ更新条件"
scope: [default]
origin: manual
review:
  state: proposed
  reviewedRevision: null
```
from/toは型に応じて検証。逆引きはインデックスから生成し別保存しない。
|関係|方向|
|---|---|
|refines|上位要求→下位要求|
|allocated_to|要求→コンポーネント|
|implemented_by|要求→RTL artifact/構文アンカー|
|verified_by|要求→検証パタン/SVA|
|realized_by|パタン→テストコード/sequence|
|observed_by|パタン→checker/coverage|
|evidenced_by|パタンまたはSVA→実行証跡|
|illustrated_by|要求→図/タイミングチャート|
|constrained_by|要求/コンポーネント→制約|
|depends_on / affects|明示的な依存/影響|
|conflicts_with|矛盾候補、対称|

1要求対多数、1コード範囲対多数を許可。包含階層/refinesの循環禁止。一般依存グラフの循環は表示し探索はvisitedで終了。間接リンクは経路・ホップ数付きで表示し、直接リンクと混同しない。AI推定はorigin=ai、モデル/根拠/生成日時・入力版付きのproposed。

## 5. パタン例（同期FIFO、仕様上full時の同時read/writeでもwrite不受理と仮定）
```yaml
id: VP-FIFO-003-02
kind: VerificationPattern
title: Full状態で連続書き込み要求
requirements: [REQ-FIFO-003]
viewpoints: [boundary, backpressure]
profiles: [default]
preconditions:
  - "reset解除済み"
  - "FIFOをDEPTH個で満杯にする"
stimulus:
  - step: 1
    action: "rd_en=0, wr_en=1 を3クロック維持"
expected:
  - "wr_accept=0"
  - "write pointer、格納済データ、occupancy不変"
observables: [wr_accept, wr_ptr, occupancy, scoreboard]
method: simulation
```
期待結果の判定主体（scoreboard/assertion/manual）と根拠を明示する。自然言語は実行可能な式と区別。SVA/テストコードとの関連はリンクで管理。条件付き要求とパラメータ適用範囲を必須にする。

## 6. 状態と証跡
独立した軸を持つ。単一の緑チェックにまとめない。
- 解決: resolved / ambiguous / missing / unsupported
- リンクレビュー: proposed / approved / rejected / stale
- 実装確認: unknown / reviewed / mismatch（人または特定チェックによる判断）
- 検証実行: not_run / pass / fail / inconclusive / stale / blocked
- カバレッジ: unknown / measured / target_met / target_unmet、分母と除外理由
- 適用性: applicable / NA / undecided

EvidenceRun: runId, tool/version, command/config digest, RTL/spec/test revision, profile, seed, started/ended, per-pattern status, assertion attempts/failures/vacuity情報（取得可能時）、coverage metric/unit/denominator, artifact path/hash, provenance(real/imported/synthetic)。テスト終了コードのみをパタンPASSに転用しない。人工サンプルは画面に DEMO と表示し実証跡の集計から除外。
要求・リンク先・コンパイル構成・テスト・判定条件変更時は依存関係に応じてstale。無関係変更で全結果を一律無効にしないが、不明時は保守的にstale。旧結果は保存し現行結果としては数えない。

## 7. 集計と検査
必須リンク充足率 = 承認済みかつ解決済みの必須関係を全て満たす applicable要求数 / applicable要求数。要求ごとに必要な関係集合を定義する。適用未決・NAは別件数。検証実行率、PASS率、観点充足率は別々の分母を表示する。空分母は N/A。
検査ID: ID-001重複/再利用、REF-001参照欠落、ANC-001未解決、ANC-002多義、REV-001陳腐化、TRC-001必須リンク欠落、TRC-002型不整合、VP-001期待/観測点欠落、EV-001版/設定不一致、EV-002証跡欠落、COV-001適用未決、HIER-001包含循環、SEC-001不正パス。waiverは規則・対象・版・理由・承認者・期限必須。期限切れはエラー。
