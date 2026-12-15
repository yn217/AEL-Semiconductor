# 72 検証Coverage Dashboard v0.14

## 1. 範囲
P0。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
計画、実装リンク、実行、PASS、測定coverageを別指標。IP/profile別分母、除外、unknownを表示。指標から未達義務、checkpoint、原文へ。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-72-01: 分母不明なら率なし、旧PASSとDEMO除外。
- GUI-72-02: 版変更・遅延応答で誤表示なし。
- GUI-72-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-72-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-72-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。

## 6. Coverage画面詳細（v0.21）
M2は24の計画/リンク/実行/結果の一覧。測定Functional/Code Coverage統合はM3以降。
### 6.1 画面
上部にscope/IP/profile/snapshot/run filter、集計条件、鮮度。中央はIP階層表で義務数、計画充足、実装リンク、実行、PASS、未決、除外を列表示。測定coverageは別タブでmetric/instance/bin別に表示。巨大KPIカードで本文を占有しない。各セルは分子/分母と状態を表示し、分母不明はダッシュと理由。
### 6.2 集計データ
MetricSlice {scopeDigest,metricKind,numerator?,denominator?,excludedCount,unknownCount,staleCount,syntheticCount,memberRefs,aggregationPolicyRef}。各指標の計数単位は24/57/58を優先。異metricやprofileを平均しない。分母が0/nullなら率なし。計画承認と実行PASSを独立。測定未取得を0 hitにしない。承認済みwaiverは65の規則に従い既知FAILをPASSへ変換しない。
### 6.3 操作
指標クリック→該当member一覧→義務/checkpoint→Compareへ。集計と詳細のscopeDigestを照合し、フィルタが変われば新規取得。旧応答を破棄。CSV出力は同一scopeと分母内訳を添付。未知件数は推定しない。
### 6.4 受入追加
COVUI-D01 分母0/nullで率なし。COVUI-D02 旧PASS/DEMO除外。COVUI-D03 0 hit/未計測分離。COVUI-D04 100%計画でも未実行を表示。COVUI-D05 drilldownの件数と根拠一致。COVUI-D06 filter連続変更の誤集計なし。
