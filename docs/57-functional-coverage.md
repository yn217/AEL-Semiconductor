# 57 Functional Coverage v0.13

## 1. 適用範囲
P0。既存09,24の詳細化。MVPは既存11の手動登録・閲覧・リンクを維持し、自動解析・外部実行は後続。既存19のschema v1を無断変更しない。

## 2. データ契約
拡張型候補: CovergroupInstance, Coverpoint, Bin, Cross, CoverageSample。stable ID、snapshot/profile、instance、原文anchor、artifact digest、取得元、承認状態を保持。定義・候補・実行証跡を別管理。取得不能とゼロを区別。

## 3. 機能要求
定義と実測を分離。sample event、iff、bin範囲、wildcard、transition、ignore/illegal、cross、goal、weight、instance/profileを保持。hit countと分母を保存。未取得binは0 hitとしない。仕様義務との対応は承認付き。

## 4. 処理・整合性
入力を版固定し、型・参照・適用構成・証跡の整合性を検査する。未対応のtool属性は原データを保持しunknownとする。09のRequirement→Acceptance→Obligation→Pattern→Checkpoint→Evidenceを維持。リンク存在だけで検証済みにしない。変更影響は10に従いstale化し、過去結果を保持する。

## 5. ブラウザWorkbench
bin表とcross matrixを仮想スクロール。セル選択で仕様条件、covergroupコード、hit runへ移動。未定義・未計測・0 hit・hitを区別。 選択ID、snapshot、profileを共通Viewerで同期。戻る操作で選択とscrollを復元。発光なし、色と文字の併用、欠落根拠を明示。

## 6. API・CLI・MCP
20のsnapshot付き読み取りと診断契約を再利用。拡張endpoint/schemaは実装前レビューで確定。外部tool実行は自動承認しない。AI推定は候補として保持。

## 7. 評価・受入
2×3 crossの6セル中1 ignore、1未計測、3 hit、1 zeroの例で分母5、既知hit3、未計測1を表示し確定率と誤認させない。
- V57-AT-01: 上記fixtureの期待結果を独立oracleで確認。
- V57-AT-02: 欠落・不一致・不明状態を区別。
- V57-AT-03: 原文、コード、検証証跡へ双方向移動。
- V57-AT-04: 異snapshot/profileの証跡を混用しない。
- V57-AT-05: 未実行・DEMOを実績に含めない。

## 8. 未決事項
正式schema/API、adapter実装、fixture実ファイル、性能測定、実ブラウザ試験は未実施。本書は初稿。
