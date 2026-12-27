# 59 SVA・Assertion v0.13

## 1. 適用範囲
P0。既存09,13の詳細化。MVPは既存11の手動登録・閲覧・リンクを維持し、自動解析・外部実行は後続。既存19のschema v1を無断変更しない。

## 2. データ契約
拡張型候補: Property, AssertionInstance, AttemptSummary, AssertionEvidence。stable ID、snapshot/profile、instance、原文anchor、artifact digest、取得元、承認状態を保持。定義・候補・実行証跡を別管理。取得不能とゼロを区別。

## 3. 機能要求
assert/assume/cover、clocking event、disable iff、antecedent/consequent、overlap/nonoverlap、delay範囲、bind instanceを保持。attempt、failure、vacuity、disabled、pendingは取得可能な範囲で別記。構文解析だけで意味等価を保証しない。

## 4. 処理・整合性
入力を版固定し、型・参照・適用構成・証跡の整合性を検査する。未対応のtool属性は原データを保持しunknownとする。09のRequirement→Acceptance→Obligation→Pattern→Checkpoint→Evidenceを維持。リンク存在だけで検証済みにしない。変更影響は10に従いstale化し、過去結果を保持する。

## 5. ブラウザWorkbench
左に仕様の時間条件、右にpropertyとbind、下にsample edgeとattempt波形。 選択ID、snapshot、profileを共通Viewerで同期。戻る操作で選択とscrollを復元。発光なし、色と文字の併用、欠落根拠を明示。

## 6. API・CLI・MCP
20のsnapshot付き読み取りと診断契約を再利用。拡張endpoint/schemaは実装前レビューで確定。外部tool実行は自動承認しない。AI推定は候補として保持。

## 7. 評価・受入
A |=> BとA |-> Bを別期待時点として扱う。antecedent未成立によるvacuous successを実質検証済みにしない。
- V59-AT-01: 上記fixtureの期待結果を独立oracleで確認。
- V59-AT-02: 欠落・不一致・不明状態を区別。
- V59-AT-03: 原文、コード、検証証跡へ双方向移動。
- V59-AT-04: 異snapshot/profileの証跡を混用しない。
- V59-AT-05: 未実行・DEMOを実績に含めない。

## 8. 未決事項
正式schema/API、adapter実装、fixture実ファイル、性能測定、実ブラウザ試験は未実施。本書は初稿。

## 9. 詳細実装契約 v0.23（レビュー案）
### 9.1 型
PropertyDefinition {id,kind,clockEvent,disableCondition?,antecedentRef?,consequentRef?,implicationKind?,delayRange?,sourceSpans}。AssertionInstance {definitionRef,bindTargetRef,instanceRef,profileId}。AttemptSummary {runId,assertionInstanceRef,attemptCount?,nonvacuousPassCount?,vacuousCount?,failCount?,disabledCount?,pendingCount?,toolSemanticsRef}。取得できない統計はnull。tool固有の数え方を明示。
### 9.2 時間と根拠
13のASTでclocking、disable iff、前件、後件、sampled value functions、bindを別spanにする。単一cycle前件Aの例ではA |-> Bは同じsample edgeのB、A |=> Bは次sample edgeのB。sequence前件は終端を基準とする。post NBAの期待を同edge sampled値で検査したと誤解しない。同期reset仕様とdisable iffの評価を同一視しない。非対応構文はunknown。
### 9.3 結果評価
assert/assume/coverを区別。attempt0、vacuousのみ、disabled、pending、実失敗を別表示。checkpointに必要な前件成立・観測・完了を照合し、vacuousのみや統計不明を自動PASSにしない。SVAが確認する範囲が仕様期待の一部なら残りの義務を保持。複数assertionの集約は承認済み規則のみ。
### 9.4 GUI
原文時点、property内の前件/後件/clock/disable、bind instance、attempt時系列を同期選択。期待タイミングと実測波形を分離。
共通のID・snapshot/profile・原文根拠は19/89に従う。正式拡張型と外部adapterは別契約レビュー。MVPの手動登録・閲覧・リンク範囲を維持。
### 9.5 詳細受入（未実行）
- SVA-D01: 単一cycle Aの|->と|=>の時点差。
- SVA-D02: attempt0をPASSにしない。
- SVA-D03: vacuousのみを非空虚成功にしない。
- SVA-D04: pendingを未完として保持。
- SVA-D05: assumeをassert結果と混同しない。
- SVA-D06: bind先別instanceを区別。
