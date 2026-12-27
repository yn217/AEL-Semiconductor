# 11 MVP実装指示・契約・開発タスク v0.2

## 1. 開発の優先順位
Workbenchの左右比較の品質が最優先。実行形態はブラウザ版Web UIを必須とする（[27](../workbench/27-browser-workbench-runtime.md)）。M0で画面だけでなく操作できる実データfixtureを作成、M1で同じfixtureをCoreの解析結果に置き換え、M2で実運用可能なレビューまで到達する。新しいUIを毎段階で作り直さない。フロントエンドのmockと実APIは共通型を使用する。

## 2. 具体的な開発タスク
|ID|作業|依存|成果と完了条件|
|---|---|---|---|
|DEV-001|技術選定スパイク|なし|Windows/Linuxでブラウザ版起動、slang/Markdown/Monacoの位置情報、同一origin配信を検証|
|DEV-002|画面シェルとデザイントークン|なし|Chrome/Edgeで動作するWeb UI、ナビ、2ペイン、関連バー、ライト/ダーク、リサイズ|
|DEV-003|FIFO仕様・RTL・パタンfixture|なし|05/08/09の規範に沿う実ファイル、正解spanと失敗fixture|
|DEV-004|タブ・選択・履歴状態管理|002,003|07の状態遷移、Follow、ピン留め、連続操作の試験|
|DEV-005|Markdown/RTL比較表示|002,003,004|文/セル/式の精密ハイライト、双方向ジャンプ|
|DEV-006|検証パタン表/詳細・SVA比較|005|同じ選択を保持して右タブを切替、期待ごとのトレース|
|DEV-007|schemaとmodel loader|001,003|型、参照、ID、改版、エラーを検査|
|DEV-008|Markdown source map|001,007|日本語/表/CRLF/選択位置の正確な変換|
|DEV-009|SV source adapter|001,007|module、assign、always、条件式、SVAのspanとsymbol抽出|
|DEV-010|resolver・index|008,009|一意/曖昧/欠落/変更を区別、逆引き、複数span|
|DEV-011|CLI・rule engine|007,010|check/inspect/trace/contract、strictのexit code|
|DEV-012|snapshot API|010,011|版を固定した応答、エラー/ページング/競合|
|DEV-013|Workbench実API接続|006,012|mockを外しfixtureから索引した実データで同操作|
|DEV-014|matrix・検証計画|013|要求/義務/パタン/実装/証跡の不足と分母を表示|
|DEV-015|レビュー・リンク提案|012,013|sidecarへのdraft/承認/却下、競合防止、履歴|
|DEV-016|証跡manifest取り込み|007,011|checkpoint判定、DEMO/stale/未実施/FAIL区別|
|DEV-017|安全・性能・UI回帰|013–016,019,020|05/07/08/09/10/33/34のMVP受入、性能記録、操作証跡|
|DEV-018|導入ガイド|017,019,020|新規/既存プロジェクトの再現手順、制限事項、トラブル対処|
|DEV-019|組合せ検証・決定表|007,013,014|33の手動小規模条件表、セル単位の期待/根拠/不足、schema/API契約レビュー、DT受入|
|DEV-020|動作組合せ・時系列ビュー|019,015|34のOperationペア、同時/前後/重複/介入、時系列表、根拠ジャンプ、同期FIFO試験、OPCのM2受入|
M0: DEV-002〜006（001も並行可）。M1: DEV-001,003,007〜012。M2: DEV-013〜020。DEV-019/020は既存比較ビュー成立後に実装し、DEV-017/018の完了条件へ組み込む。高度な自動探索/非同期/複雑IPは後続。M0のfixtureに基づく結果はDEMO表示。全タスクを一つの巨大PRにしない。

## 3. API共通契約
GET要求はsnapshotを明示。currentの指定は最初の取得のみ許可し、追跡操作では返された固定IDを使用。
```json
{
  "snapshotId": "snap-001",
  "profileId": "default",
  "data": {
    "selectedEntityId": "REQ-FIFO-003",
    "links": [
      {
        "id": "TR-FIFO-003-A",
        "relation": "implemented_by",
        "direct": true,
        "reviewState": "approved",
        "resolutionState": "resolved",
        "targetArtifactId": "ART-FIFO-RTL",
        "spans": [
          {"anchorId":"ANC-WR-01","role":"admission","startLine":42,"startColumn":3,"endLine":43,"endColumn":32}
        ]
      }
    ]
  },
  "diagnostics": [],
  "nextCursor": null
}
```
上記は仮データ。start/endは02の規約。APIで構文解析の可否、内容版、証跡provenanceを確認できること。エラーは {code,message,diagnosticId,retryable,details} を含む。HTTP 200の空配列と未索引/unsupportedを混同しない。検索cursorはsnapshot/filterと結び付け、異なる条件では拒否。UI型はAPI schemaから生成または契約テストで一致を検証。

## 4. MVP fixture契約
examples/sync_fifo に以下を用意する（実装時）。
- specs/fifo.md: 概要、信号表、write/read、full/empty、同時動作、reset、タイミング、例外。
- rtl/sync_fifo.sv: 単一クロック同期reset、32bit、DEPTH=8、非fall-through、full同時read/writeではreadのみ、empty同時ではwriteのみ。05の要求を満たす。read latencyは1 accepted edge後の登録応答として具体的に定義し、SVAのsamplingと一致を確認する。
- verif/fifo_sva.sv: 受付条件、pointer/occupancy更新、reset、wrap、順序性などを対象別に分ける。1 propertyで全仕様を確認済み扱いにしない。
- verif/patterns/: 最低12パタン、各checkpoint、観点、適用性、リンク。
- .sael/: 要求・アンカー・レビュー・構成。正しいリンク、不足、候補、stale、曖昧を含む表示用の複数fixture。
- evidence/: DEMO manifestは実証跡と明確に区別。利用可能なシミュレータによる実結果は実行コマンド・ログとともに別管理。
- tests/fixtures/: コメント挿入、条件反転、構文複製、削除、仕様変更、証跡不一致、文字コード、長文。
正解spanはテストoracleとして独立に保持。実装が抽出したspanそのものを期待値に流用しない。

## 5. 開発ルール
新規コードは型と診断契約を明確にする。UIで判定ロジックを複製しない。RTLを正規表現のみで解析しない。承認済みリンク・証跡をテストや画面のために偽造しない。デモは分離。既存仕様に矛盾を見つけた場合は差分と根拠を提示し、勝手に仕様変更しない。
各PRに対象DEV/要求/受入ID、実装範囲、未対応項目、再現コマンド、実行結果、UI変更ならスクリーンショットと操作記録を添付。FAILを隠すskipやハードコードを禁止。MUST未達なら未完とする。

## 6. 未決事項とスパイク判定
- 記述言語: 独自YAML+JSON SchemaをMVP仮採用。本家AEL/KCL互換は別の調査とライセンス確認が必要。
- SV parser: slangのWindows配布、位置情報、マクロ、SVA、UVM対応を実測して決定。
- backend: Python候補。API framework、依存バージョン、配布方式をDEV-001で決定。
- ライセンス: 未決。第三者コードの取り込み前に確認。
- 既存図/タイミングエディタ: API互換未確認、M4で契約を設計。
- 性能: 03/05の目標値は未計測。計測条件と未達を報告する。
以上は製品所有者が未指定のため提案として記録する。

## 7. DEV-019/020追加詳細（v0.10）
DEV-019は35のM2有限列挙・cursor・未展開表示、DEV-020は36のM2手動Gapレビュー・draft・原文比較を含む。EXP/GREV受入のうちM2対象を実施。solver/自動状態探索はM3、AI抽出はM4の別タスクとして設計し、MVPに混入させない。

## RTL候補生成の部分再試行

RTL候補生成で割当の通信・検証に失敗した場合、結果を `incomplete_search` とし、成功した割当と失敗範囲を保持する。同一snapshot・同一プロバイダーの条件で、利用者の操作により未完了の割当だけを再試行できる。計画段階で割り当てられなかった範囲は再試行対象外とし、再計画を要する。候補の承認状態は変更しない。

再起動後の復元、成功済み割当の非再実行、版変更時の拒否は `tests/test_task_execution.py` で確認する。

検証パタン候補生成にも同じ部分再試行を適用する。完了件数は成功した割当数を示す。被覆不足や候補上限だけが理由の場合は再試行対象にせず、未被覆項目の確認や再計画へ進む。再起動後の再試行は `tests/test_pattern_checkpoint.py` で確認する。

再開時は現在のプロバイダー設定について、有効状態、モデル、実行場所、能力、機密区分、入力上限を再確認する。設定が割当と合わなくなった場合は再計画する。外部送信の許可も再確認する。

画面の部分再試行は `python tests/inapp_retry_server.py` のURLを内蔵ブラウザで開き、「ツール」から「AI候補を探す」を選んで確認できる。隔離したFIFOコピーと合成のローカル実行を使用する。候補被覆や実モデルの品質を証明する試験ではない。

候補応答の検証では固定数の原文読み取りセッションに加え、超過した同一ファイルの連続参照を共有する。切替時と検証終了時に版を確認する。`tests/test_source_columns.py` は再利用回数と版変更の拒否を検査する。

RTL・検証パタンの計画画面では予約済み呼出し数、残予算、割当数、再試行を含む最大予約数を表示する。プロバイダーの実行アダプターが未設定の場合は最大予約数を未確定とする。予約は保守的に消費するため、実際の通信回数とは一致しない場合がある。予算は計画表示時点の値であり、実行時に再確認する。

検証パタン計画は RTL・要求計画と同じバックグラウンドジョブで実行する。取消は文脈準備・バッチ分割・ルーティングの境界で確認し、取消済み計画を公開しない。共有文脈索引の構築中は構築終了まで取消の反映を待つ場合がある。`tests/test_plan_job_responses.py` でジョブと取消の応答契約を確認する。
