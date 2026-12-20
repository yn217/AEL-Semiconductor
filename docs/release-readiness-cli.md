# リリース準備判定 CLI

docs/100 のレビュー案を確認するための読み取り専用ローカル判定です。
`python release_gate.py manifest.json` で JSON を出力します。
終了コードは準備完了候補が 0、阻害要因ありが 1、入力不正が 2 です。
承認状態への変更は行いません。

入力には `scope`、`gates`、`evidence` を指定します。
scope は baselineCommit、snapshotId、profileId、fixtureDigest と requiredGateIds を持ちます。
必須 ID は scope、must、contracts、browser_e2e、performance、security、
offline_recovery、independent_review です。対象範囲の追加ゲートも列挙します。

各 gate は id、status、evidenceRefs を持ちます。pass の証跡には id、
gateId、scope と一致する四つの識別子、provenance=execution、result=pass、
command、environment、artifact、sha256 を指定します。artifact は入力ファイルの
ディレクトリからの相対パスです。独立レビューには reviewerType=human と
reviewRef が必要です。追加ゲートを NA にする場合は reason と approvalRef を指定し、
対応する証跡に provenance=human_approval、reviewerType=human、
result=approved と現行版の識別子・ファイルハッシュを記録します。

この判定は提出された記録の整合とファイルのハッシュを確認します。
試験内容の十分性、レビュー担当者の本人性、記録の真正性は独立レビューで確認します。
実行や承認を自動生成しません。
