# 63 Regression管理 v0.13

## 1. 適用範囲
P1。既存09,18,25の詳細化。MVPは既存11の手動登録・閲覧・リンクを維持し、自動解析・外部実行は後続。既存19のschema v1を無断変更しない。

## 2. データ契約
拡張型候補: RunManifest, TestAttempt, RegressionBatch, RetryRelation。stable ID、snapshot/profile、instance、原文anchor、artifact digest、取得元、承認状態を保持。定義・候補・実行証跡を別管理。取得不能とゼロを区別。

## 3. 機能要求
test、seed、profile、RTL/spec/verif hash、tool、compile/run options、開始終了、artifact digestを保持。retryは別attempt、fail履歴を消さない。infra error、timeout、canceled、not_run、test failを区別。

## 4. 処理・整合性
入力を版固定し、型・参照・適用構成・証跡の整合性を検査する。未対応のtool属性は原データを保持しunknownとする。09のRequirement→Acceptance→Obligation→Pattern→Checkpoint→Evidenceを維持。リンク存在だけで検証済みにしない。変更影響は10に従いstale化し、過去結果を保持する。

## 5. ブラウザWorkbench
batch一覧、test×profile×seed表、失敗比較、再現コマンドの表示。実行は明示承認と外部runner。 選択ID、snapshot、profileを共通Viewerで同期。戻る操作で選択とscrollを復元。発光なし、色と文字の併用、欠落根拠を明示。

## 6. API・CLI・MCP
20のsnapshot付き読み取りと診断契約を再利用。拡張endpoint/schemaは実装前レビューで確定。外部tool実行は自動承認しない。AI推定は候補として保持。

## 7. 評価・受入
同一seedでも異revisionは別run。retry passで初回failを隠さない。manifest再取込は冪等。
- V63-AT-01: 上記fixtureの期待結果を独立oracleで確認。
- V63-AT-02: 欠落・不一致・不明状態を区別。
- V63-AT-03: 原文、コード、検証証跡へ双方向移動。
- V63-AT-04: 異snapshot/profileの証跡を混用しない。
- V63-AT-05: 未実行・DEMOを実績に含めない。

## 8. 未決事項
正式schema/API、adapter実装、fixture実ファイル、性能測定、実ブラウザ試験は未実施。本書は初稿。
