# 56 検証パタン詳細記述 v0.13

## 1. 適用範囲
P0。既存09,19,34の詳細化。MVPは既存11の手動登録・閲覧・リンクを維持し、自動解析・外部実行は後続。既存19のschema v1を無断変更しない。

## 2. データ契約
拡張型候補: PatternStep, Checkpoint, ObservationBinding。stable ID、snapshot/profile、instance、原文anchor、artifact digest、取得元、承認状態を保持。定義・候補・実行証跡を別管理。取得不能とゼロを区別。

## 3. 機能要求
09の正規フィールドを維持。前提、刺激step、repeat、並行group、終了条件、期待値、観測点、義務参照を明示。step間の依存とdomain別時点を定義。自然言語は実行式と区別。刺激のみのパタンを合格にしない。

## 4. 処理・整合性
入力を版固定し、型・参照・適用構成・証跡の整合性を検査する。未対応のtool属性は原データを保持しunknownとする。09のRequirement→Acceptance→Obligation→Pattern→Checkpoint→Evidenceを維持。リンク存在だけで検証済みにしない。変更影響は10に従いstale化し、過去結果を保持する。

## 5. ブラウザWorkbench
左に原文と条件表、右にstep/checkpoint表、UVM sequence/checkerを切替。各期待に根拠と観測時点を表示。 選択ID、snapshot、profileを共通Viewerで同期。戻る操作で選択とscrollを復元。発光なし、色と文字の併用、欠落根拠を明示。

## 6. API・CLI・MCP
20のsnapshot付き読み取りと診断契約を再利用。拡張endpoint/schemaは実装前レビューで確定。外部tool実行は自動承認しない。AI推定は候補として保持。

## 7. 評価・受入
Full FIFOでwrite拒否、pointer保持、occupancy保持を別checkpoint化。1つ未評価なら全体incomplete。
- V56-AT-01: 上記fixtureの期待結果を独立oracleで確認。
- V56-AT-02: 欠落・不一致・不明状態を区別。
- V56-AT-03: 原文、コード、検証証跡へ双方向移動。
- V56-AT-04: 異snapshot/profileの証跡を混用しない。
- V56-AT-05: 未実行・DEMOを実績に含めない。

## 8. 未決事項
正式schema/API、adapter実装、fixture実ファイル、性能測定、実ブラウザ試験は未実施。本書は初稿。
