# AI 作業ポリシーの設定

候補処理は承認済みポリシーがない場合に停止する。ローカル実行でも同じ条件を適用する。
起動時に `SAEL_AI_WORK_POLICY` へ管理者が管理する JSON ファイルのパスを指定する。
API から起動する場合は `run(ai_work_policy=...)` でも指定できる。
プロジェクト内のファイルを自動的に承認済みとして読み込むことはない。

ポリシーには requiredObligationIds、obligations、禁止条件を記録する。
内容の確認後、`ai_policy_gate.policy_digest` で計算した値を policyDigest に設定し、
承認者が approved と approvedBy を設定する。内容変更時は再承認が必要となる。
外部送信には allowExternalSend と起動時の external_send_enabled の両方が必要となる。

ファイルの書込み権限は管理者に限定する。digest は内容の一致を検査するもので、
承認者の本人性や独立したレビューを証明する署名ではない。

実行には別途 `SAEL_AI_POLICY_APPROVALS` に管理者管理の承認記録 JSON のパスを指定する。
記録は認証・権限確認済みの承認者について管理者が登録する配列で、各要素に
`approved`、`authorityRef`、`approvalRef`、`reviewer`、`projectRef`、`revision`、`policyDigest` を含める。
ポリシーの `projectRef`、`revision`、`approvedBy`、`policyDigest` と照合する。
承認記録が未設定の場合は候補処理を拒否する。承認記録の生成・本人確認はホストの管理手順で行う。
