# 36 仕様漏れレビュー・修正影響 Workbench v0.10

## 1. 目的
33〜35で発見した不足を、仕様作成者と検証担当が原文を比較して解決する。単なるIssue一覧ではなく、条件・期待・根拠・影響・修正案を一体表示。M2は手動レビューとdraft、M3以降に探索連携、M4にAI修正候補。正本の自動変更は禁止。

## 2. GapRecord契約案
{id,kind,caseRefs,expectationRefs,requirementRefs,sourceAnchors,searchScope,reason,assumptions,snapshotId,profileId,reviewState,disposition,proposalRefs,impactRefs,history}
kind: missing_expected, ambiguous_condition, conflicting_rules, missing_priority, missing_side_effect, missing_timing, missing_recovery, missing_plan, missing_implementation_link, missing_evidence, incomplete_search。
reviewState: candidate/confirmed/rejected/stale。disposition: open/needs_input/draft_ready/awaiting_change/recheck/resolved/accepted_risk。confirmedは人の判断。accepted_riskは仕様充足やPASSではない。検索範囲不足と仕様未定義を混同しない。複数診断は同じcaseへ関連付け、統合時に元IDを残す。

## 3. 画面構成
上部: IP/階層/profile/snapshot、診断種別、担当、状態、検索。件数は候補/確定/未判定/解決を別表示。
左ペイン: Gap一覧と条件マトリクス。選択したcaseの初期状態、動作、phase、時間、資源、期待ごとの不足を表示。
中央・右: 通常の左右比較Viewerを再利用。左に仕様原文（複数根拠をタブ/連続範囲で表示）、右にRTL/検証パタン/修正案/タイミングを切替。原文がない場合は検索範囲と未取得資料を表示し架空のspanを作らない。
下部ドロワー: 反証、関連case、変更影響、レビュー履歴。常時全トレース線を描かない。発光なし、低彩度、色と文字の併用。選択とスクロールを保持しマトリクスへ戻れる。

## 4. レビュー操作
- 「根拠を追加」: 実在する原文spanを選び、一般規則からの導出なら条件・推論を記録。
- 「仕様未定義を確認」: 検索範囲、対象期待、未取得資料の有無を確認。未取得がある場合は限定範囲での判断と明記。
- 「仕様矛盾を確認」: 競合する規則を左右表示。優先順位の根拠を選択。根拠がなければ自動選択禁止。
- 「対象外/到達不能」: 適用範囲と根拠、承認者を要求。禁止刺激の拒否義務を消さない。
- 「修正案作成」: 原文への差分、追加条件、期待、時点、例外、影響caseをdraft化。未決値はTBD。
- 「検証パタン案作成」: 承認済み期待を使い刺激、観測、時点、checker、義務参照を生成。未定義期待は設計判断待ち。
- 「再評価」: 新snapshotで同じcaseと影響範囲を評価。旧版PASSは現行合格にしない。

## 5. 修正案と影響
Proposalにはbase snapshot、対象artifact、anchor、旧文digest、差分、理由、対象gap、影響するOperation/Case/Requirement/Obligation/Pattern/RTL/SVA/Diagram/Timingを保持。変更先が複数文書なら一括レビュー単位を設ける。影響リンクは直接/推定を区別。正本への反映は明示承認とGitレビュー、競合時は再ベース。変更後は索引更新、条件再展開、期待再評価、旧承認の有効性確認、必要な再検証を行う。
例: FIFO Full同時read/writeでwriteも許容する変更案は既存仕様の変更であり単なる漏れ修正ではない。受付式、occupancy、pointer、memory、同時アクセス、データ順序、既存パタンに影響する。既存REQ-FIFO-003/007を無断で変更しない。

## 6. 終了条件
gapをresolvedにできるのは、根拠追加/正本変更/承認済み対象外等の処置が現行版で確認され、当該診断が解消した場合。仕様修正済みとRTL修正済み、検証計画済み、検証PASSは独立。修正によって新しい不足が生じた場合は別gapを作成し関連付ける。候補の一括却下や件数減少を品質指標にしない。

## 7. 受入
GREV-AT-01: 未定義候補と根拠未確認を別表示し、原文へ双方向ジャンプ。
GREV-AT-02: 競合規則を左右比較し、優先順位なしで期待を決定しない。
GREV-AT-03: 仕様修正案が正本に自動反映されない。
GREV-AT-04: snapshot変更で旧案の競合を検出し再レビュー。
GREV-AT-05: 一つの期待の修正から複数義務・パタンへの影響を表示。
GREV-AT-06: 仕様解決済みでもRTL/検証未対応を残す。
GREV-AT-07: キーボード、フィルタ、戻る操作、原文位置保持を実ブラウザで確認。

## 8. M2レビュー状態機械・書込詳細（v0.18）
GapRecordはid,revision,kind,caseRefs,expectationRefs,requirementRefs,sourceAnchorRefs,searchScope,reason,snapshotId,profileId,reviewState,disposition,history[]。searchScopeはartifactRefs, inspectedUnitRefs, missingUnitRefs, queryTextを持つ。未取得資料があれば限定範囲の確認と明示し全仕様欠落とは断定しない。historyはappend-only、actorId,action,baseRevision,at,reason,previousState,nextStateを保存。
状態遷移: candidate→confirmed/rejected（人の操作）、confirmed/rejected→stale（根拠版変更）、stale→candidate（再評価）。confirmedのdispositionはopen→needs_input/draft_ready/awaiting_change→recheck→resolved。accepted_riskは明示承認と理由必須、PASSには数えない。rejectedは理由と反証根拠必須。resolvedには現行snapshotでの再評価参照と診断解消が必須。旧履歴を削除しない。
追加APIの操作はexpectedRevision、expectedSnapshotId、profileIdを必須とし（保存draftのbaseSnapshotIdは由来情報）、競合は409、権限不足403、参照不正422。候補の生成は承認を伴わない。修正案は既存Proposal契約を再利用し、原文差分と旧digestを保存。M2では手動の直接影響リンクを表示し、推定影響は候補として区別。正本変更は既存Gitレビュー手順。
GREV-D01 候補から直接resolvedを拒否。GREV-D02 不足資料ありの確認は限定範囲。GREV-D03 同時承認の後着を409。GREV-D04 旧snapshotの解決を拒否。GREV-D05 仕様解決後もRTL/検証不足を残す。GREV-D06 accepted_riskをPASSにしない。GREV-D07 変更案を作成しても原文digest不変。

## v0.26 追加型の統一候補
[組合せ検証機械可読データ契約](../combination-analysis/combination-record-contract.md) と candidate schema を参照。旧フィールド列挙は設計経緯として保持し、候補実装では新契約を使用する。既存正本schema v1への正式統合は未完了。

## v0.28 承認遷移候補
[ケース同一性・Gap承認遷移](../combination-analysis/combination-identity-review-contract.md) の表を追加型の実装候補に使用。旧Review履歴は保持。正式統合未済。

## ローカル修正案ワークスペース

動作組合せの期待から原文範囲を選び、修正後の文章と理由を下書き保存できる。保存時にsnapshot、profile、候補ファイルdigest、原文アンカーを再照合する。原文は変更しない。版が変わった下書きは旧版表示とし、そのまま更新できない。

下書きはプロジェクト内の `.sael-workbench/review.sqlite` に版ごとに追記する。再送は同じrequest IDと内容で照合し、同時更新はrevisionで競合検出する。旧版は原文を確認して明示的に引き継ぐ。対象アンカーが解決できない場合やprofileが異なる場合は引き継げない。このローカル作業DBは Git 管理対象外であり、必要に応じて別途バックアップする。正本への公開と正式なProposalへの移行は未実装。

修正案一覧と版履歴は20件ずつ取得する。履歴から当時の原文、修正案、理由を読み取り専用で確認できる。履歴取得は対象caseとexpectationに限定する。

対象試験は `python -B -m unittest discover -s tests -p test_gap_drafts.py`。内蔵ブラウザの保存試験は `--review-sandbox` の一時コピーで実行する。

## 手動ギャップレビュー

不足候補の「手動レビュー」から確認、却下、追加情報依頼を記録できる。
記録は `.sael-workbench/gap-actions.sqlite` に保存し、担当者名、理由、
限定範囲の確認、版と前回操作を保持する。担当者名は自己申告であり本人認証は行わない。
根拠が変わった候補は旧履歴を保持して明示的に再評価する。
確認後は理由を付けてリスク受容、変更待ち、追加情報依頼を記録できる。受容後はレビューを再開できる。リスク受容は解決・検証成功の件数に加えない。現行版の再評価結果に基づく解決操作は次節を参照。

内蔵ブラウザの限定試験は `python tests/inapp_workbench_server.py --gap-sandbox --report .sael-cache/gap-review.json`
を起動し、表示URLに `?gapProbe=1` を付けて開く。隔離fixtureに不足を注入し、
手動レビュー保存まで確認する。

## 現行版での診断再確認

確認済み候補の診断が消えた場合、過去の候補を一覧に残す。
元のケースと期待 ID が現行版に存在することを確認し、同じ診断を再計算する。
担当者は再確認を記録した後、診断が解消した場合に限り解決を記録できる。
ケースや期待が欠落した場合は解決できない。版や候補ファイルが変わると再確認が必要になる。
診断の解消は RTL や検証の PASS を表さない。

## 修正下書きの関連付け

確認済みギャップにローカル修正下書きの ID と版を関連付け、draft_ready を記録できる。
対象ケース、期待、原文アンカー、snapshot、profile、候補 digest と下書きの最新版を照合する。
下書きの更新後は新しい版を指定する。関連付けは正式 Proposal の承認や正本への公開を行わない。

候補一覧はケース、期待、版、profile、候補 digest、原文アンカーで絞ってから最大40件を返す。
SQLite の JSON 関数と式インデックスを使用する。既存作業 DB の索引は次の保存時に作成するため、
初回保存では DB サイズに応じた時間がかかる。履歴は保持し、最新版だけを候補に表示する。

## 適用規則の比較

決定表のセルに複数の規則が適用される場合、「適用規則と根拠を比較」から期待、優先順位、
原文抜粋を並べて確認できる。先頭8規則、各規則の先頭12アンカーを対象とする。
個別レビューから原文へ移動できる。優先順位の根拠が不足する場合や最高順位が同順位の場合、
異なる期待を自動確定しない。隔離した競合 fixture のブラウザ試験は
`python tests/browser_decision_rule_review.py` で実行する。

### RTL・検証の対応状況

手動レビューに、関連要求ごとの RTL・検証リンクの有無と承認状態を表示する。
解決済みやリスク受容の候補でも、未関連付けの要求を残す。リンクの原文範囲へ移動できる。
実行結果はこの画面では未評価とする。隔離 fixture の確認には
`python tests/browser_gap_downstream.py` を使用する。

### 保存下書きのレビュー用出力

修正案編集画面で保存済みの現行版を JSON 出力できる。対象の版、原文アンカー、理由、
原文と修正案の差分を含む。差分はアンカー抜粋用で、ファイル全体への適用パッチではない。
版や原文が変わった場合は出力を拒否する。未保存の編集は出力できない。
出力は正式 Proposal の承認や正本への反映を行わない。
レビュー用 JSON は共有原文アンカーからの影響候補、関連 Gap、要求、義務、パタン、
RTL・検証リンクの状態と範囲も含む。各一覧は最大50件で、総数を併記する。
動作・図・タイミングへの影響と実行結果は未評価として扱う。

### 修正案の一括レビュー

保存済みの現行修正案を最大20件まとめて JSON のレビュー束として出力できます。出力時にスナップショット、プロファイル、修正案の最新版、原文アンカーを再確認します。同一ファイルで原文範囲が重なる場合は出力を拒否します。出力は下書きと影響候補の確認資料であり、原文の更新、承認、検証実行は行いません。

複数件の出力では要求・義務・パタン・Trace の逆引きをリクエスト内で共有し、同一ケースの診断と同一期待の原文確認結果も再利用します。索引は出力終了後に破棄します。`python tests/downstream_bundle_scale.py` で 1万要求・5万Trace・20件の合成データを使い、全走査との結果一致と索引構築を含む時間を測定できます。2026-12-21 の Windows / Python 3.10 測定では全走査 5535 ms、索引構築 267 ms、検索 3 ms でした。実ファイルの読込、API、ブラウザ描画はこの測定の対象外です。
