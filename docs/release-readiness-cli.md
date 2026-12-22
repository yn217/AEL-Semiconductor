# リリース準備判定 CLI

docs/100 のレビュー案を確認するための読み取り専用ローカル判定です。
`python release_gate.py manifest.json` で JSON を出力します。
終了コードは準備完了候補が 0、阻害要因ありが 1、入力不正が 2 です。
承認状態への変更は行いません。

入力には `scope`、`gates`、`evidence` を指定します。
scope は baselineCommit、snapshotId、profileId、fixtureDigest、stage、policyDigest、
requirementIds、acceptanceIds、devTaskIds、requiredGateIds、approvalRef を持ちます。
excludedIds も指定できます。approvalRef は scope_digest(scope) を scopeDigest として持つ
人の承認記録を参照します。範囲変更時は再承認が必要です。
必須 ID は scope、must、contracts、browser_e2e、performance、security、
offline_recovery、independent_review です。対象範囲の追加ゲートも列挙します。
M2 の必須要求・DEV・受入 ID は M3〜M5 でも保持します。M2 では固定ポリシーの
digest を照合します。後続段階の追加要件は別途レビューして scope に含めます。
M2〜M5 の `requirementMappingDigest` は `mapping_digest(requirementGates)` の値を指定します。
要求・受入・DEV の対応関係を scope 承認に束縛します。対応変更時は再承認が必要です。

各 gate は id、status、evidenceRefs を持ちます。pass の証跡には id、
gateId、scope と一致する四つの識別子、provenance=execution、result=pass、
testId、command、environment、expected、actual、artifact、sha256 を指定します。
期待値と実測値が未記録の場合は再現情報不足として判定を止めます。
artifact は入力ファイルの
ディレクトリからの相対パスです。独立レビューには reviewerType=human と
reviewRef が必要です。reviewRef は別の人の承認記録を参照し、その記録に
reviewerId、gateId=independent_review、scopeDigest、reviewedEvidenceId、
reviewedEvidenceSha256 を指定します。承認記録の版、対象証跡、ファイルハッシュを
照合します。追加ゲートを NA にする場合は reason と approvalRef を指定し、
対応する証跡に provenance=human_approval、reviewerType=human、
result=approved、空でない reviewerId と現行版の識別子・ファイルハッシュを記録します。
scope 承認にも reviewerId が必要です。ID の記載だけでは本人性を証明できません。

requirementGates に requirementId、acceptanceId、devTaskId、status、evidenceRefs を
対応ごとに記録します。各参照先は must ゲートの実行証跡で、同じ三つの ID と版、
コマンド、環境、ファイルハッシュが必要です。宣言された要求・受入・DEV の未対応を阻害要因にします。

この判定は提出された記録の整合とファイルのハッシュを確認します。
試験内容の十分性、レビュー担当者の本人性、記録の真正性は独立レビューで確認します。
実行や承認を自動生成しません。

## M2 ブラウザ性能証跡

performance ゲートの artifact は JSON を指定します。baselineCommit、snapshotId、
profileId、fixtureDigest は scope と一致させます。browser、viewport（1920×1080）、
fixture の requirements、traces、rtlLines と metrics を記録します。基準規模は
10,000 要求、50,000 Trace、100 万 RTL 行です。

metrics の B01、B02、B03 はそれぞれ marker、cache、trials を持ちます。
marker / cache は順に navigation_to_interactive / published_index、
selection_to_both_panes_paint / warm、open_to_target_line_paint / uncached_source です。
trials は各30件で、state、elapsedMs、correctness を記録します。成功時の
correctness は対象画面の正しい表示を確認した場合に限り true にします。
判定は p95 を 1500 / 150 / 500 ms と照合します。失敗、欠測、版不一致は阻害要因です。
既存の部分計測や Core の読み取り時間は、この証跡の代用になりません。
キャッシュ条件、計測マーカー、規模と実行環境の実態は独立レビューで確認します。

### 計測手順

コミット済みの作業ツリーで、生成データを `.sael-cache` 配下に配置します。
以下は PowerShell の例です。生成データと結果はコミット対象から除外してください。

```powershell
python -B tests/generate_scale_project.py .sael-cache/release-scale --requirements 10000 --rtl-lines 1000000 --bundle-size 100
python -B tests/add_scale_reviews.py .sael-cache/release-scale --count 35
python -B tests/scale_workbench_server.py .sael-cache/release-scale --port 8794 --report .sael-cache/release-performance.json
```

前面のアプリ内ブラウザで `http://127.0.0.1:8794/release-benchmark` を開きます。
計測中はタブを表示したままにします。各30回の生データを指定ファイルに保存します。
ブラウザとOSのキャッシュは温まる場合があります。B03 は試行ごとに新しい
Workbench iframe を使い、アプリ内のソースキャッシュを初期化します。
合成レビューは計測用であり、実設計の承認証跡には使えません。

動作確認には URL に `?smoke=1` を付けると各2回になります。
smoke、失敗、低い描画周期、識別子不一致の結果はゲートを通過できません。
計測開始時と終了時に版を照合します。追跡対象に変更がある場合は
baselineCommit を記録しません。実測値が目標を超えた場合も判定は阻害されます。
