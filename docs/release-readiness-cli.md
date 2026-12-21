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
command、environment、artifact、sha256 を指定します。artifact は入力ファイルの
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
