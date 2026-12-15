# 58 Code Coverage v0.13

## 1. 適用範囲
P1。既存13,25の詳細化。MVPは既存11の手動登録・閲覧・リンクを維持し、自動解析・外部実行は後続。既存19のschema v1を無断変更しない。

## 2. データ契約
拡張型候補: CoverageMetric, SourceRegion, Exclusion, CoverageReport。stable ID、snapshot/profile、instance、原文anchor、artifact digest、取得元、承認状態を保持。定義・候補・実行証跡を別管理。取得不能とゼロを区別。

## 3. 機能要求
line/statement/branch/condition/toggle/FSMを別metricとして保持。tool固有定義、instrumentation、instance、source digest、除外を保存。mergeは同一互換条件かつadapterが保証する場合のみ。

## 4. 処理・整合性
入力を版固定し、型・参照・適用構成・証跡の整合性を検査する。未対応のtool属性は原データを保持しunknownとする。09のRequirement→Acceptance→Obligation→Pattern→Checkpoint→Evidenceを維持。リンク存在だけで検証済みにしない。変更影響は10に従いstale化し、過去結果を保持する。

## 5. ブラウザWorkbench
RTL行のgutterにmetric別状態、階層集計から原文と関連要求へ移動。未計測と未到達を区別。 選択ID、snapshot、profileを共通Viewerで同期。戻る操作で選択とscrollを復元。発光なし、色と文字の併用、欠落根拠を明示。

## 6. API・CLI・MCP
20のsnapshot付き読み取りと診断契約を再利用。拡張endpoint/schemaは実装前レビューで確定。外部tool実行は自動承認しない。AI推定は候補として保持。

## 7. 評価・受入
line 100%でもbranch未達を残す。異なるcompile構成の結果を無断mergeしない。
- V58-AT-01: 上記fixtureの期待結果を独立oracleで確認。
- V58-AT-02: 欠落・不一致・不明状態を区別。
- V58-AT-03: 原文、コード、検証証跡へ双方向移動。
- V58-AT-04: 異snapshot/profileの証跡を混用しない。
- V58-AT-05: 未実行・DEMOを実績に含めない。

## 8. 未決事項
正式schema/API、adapter実装、fixture実ファイル、性能測定、実ブラウザ試験は未実施。本書は初稿。

## 9. 詳細実装契約 v0.23（レビュー案）
### 9.1 データ
CodeCoverageReport {runId,toolId,toolVersion,compileDigest,instrumentationDigest,sourceDigest,metricDefinitions,regionRefs}。SourceRegion {id,metricKind,instanceRef,artifactRef,sourceSpans,toolRegionKey,branchOutcome?,toggleDirection?,fsmStateOrTransition?}。RegionMeasurement {regionRef,hitCount?,status,exclusionRef?}。tool固有のcondition/branch定義を保存し相互互換を推測しない。
### 9.2 取り込みとmerge
artifact hash、compile構成、計測設定、対象instance、metric種別を照合。source span解決不能は元tool regionを残しunknown。merge条件は同一source/compile/instrumentation/metric universeまたはadapterが明示証明する互換集合。単純な%平均を禁止。runの同一重複取り込みを排除し、toolが規定するunion/合算結果だけ採用。異tool比較は別列。
### 9.3 不足判定
line、statement、branch、condition、toggle、FSMを独立評価。未計測、計測0、到達不能候補、承認済み除外を区別。到達不能には形式証跡または人の根拠が必要。line 100%でもbranch未達を保持。code coverageから仕様義務の充足を自動導出しない。
### 9.4 GUI
階層×metric表とRTL gutter。branchのtrue/false、toggle方向、FSM state/transitionの内訳を表示。source位置が不正ならジャンプしない。除外理由は65へ。
共通のID・snapshot/profile・原文根拠は19/89に従う。正式拡張型と外部adapterは別契約レビュー。MVPの手動登録・閲覧・リンク範囲を維持。
### 9.5 詳細受入（未実行）
- CCOV-D01: line100%でもbranch未達保持。
- CCOV-D02: 異compileDigest merge拒否。
- CCOV-D03: 未計測とhit0区別。
- CCOV-D04: 同run重複集計なし。
- CCOV-D05: 範囲不明は架空ハイライトなし。
- CCOV-D06: metric間の平均禁止。
