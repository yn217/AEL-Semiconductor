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

## 9. 詳細実装契約 v0.23（レビュー案）
### 9.1 データ
CoverageDefinition {id,covergroupRef,coverpointRefs,crossRefs,sampleEvent,iffRef?,options,sourceAnchors}。BinDefinition {id,parentRef,kind,rangeSpec,transitionSpec?,wildcard,atLeast,weight,sourceAnchors}。kind=normal/ignore/illegal。CoverageMeasurement {runId,definitionDigest,instanceRef,binRef,hitCount?,status,toolMetricRefs}。status=measured/not_collected/unsupported/unknown。未取得はnull、measuredの0と区別。
### 9.2 集計
通常binの分母を定義版・instance・profileで固定。ignore/illegalは通常bin hit率の分母と分離し、illegal hitは独立診断。atLeast以上でcoveredと判定できるのは測定値が既知の場合。未計測が残れば確定率を出さず、既知covered数と未計測数を併記。crossは実定義を使用し自動生成/除外されたbinを捏造しない。tool固有weight/goal/merge規則は原データを保持し互換性未確認なら再計算しない。単純bin率とtool報告率を別表示。
### 9.3 義務との対応
bin hitは刺激条件の観測であり期待値の正しさの証拠ではない。bin→義務対応は承認付き。仕様に必要な組合せがcovergroupにない場合は計画不足候補。未観測を到達不能としない。
### 9.4 GUI
covergroup/instance一覧、bin表、cross疎matrix。選択セルにsample event、iff、範囲、hit、run、原文を表示。大規模crossは可視範囲取得。分母をクリックして除外内訳。
共通のID・snapshot/profile・原文根拠は19/89に従う。正式拡張型と外部adapterは別契約レビュー。MVPの手動登録・閲覧・リンク範囲を維持。
### 9.5 詳細受入（未実行）
- FCOV-D01: 6セル中ignore1なら通常分母5。
- FCOV-D02: 3 covered/1 zero/1未計測は確定率なし。
- FCOV-D03: atLeast=2でhit1は未達。
- FCOV-D04: illegal hitを通常coveredに数えない。
- FCOV-D05: coverage hitだけでcheckpoint PASSにしない。
- FCOV-D06: 定義digest差のmerge拒否。
