# 検証実装の根拠

検証メニューの「検証実装の根拠」でパタン ID を指定すると、現行 profile の
登録済み `observed_by`、`verified_by`、`realized_by` 関連を表示します。
チェックポイント、ファイル、レビュー状態、解決済み原文位置を確認できます。
原文位置を選ぶとビューワーへ移動します。未解決の位置は推測しません。

`GET /api/v1/verification-source-inventory` は `snapshot`、`pattern`、任意の
`offset` を受け取り、最大50関連を返します。索引は snapshot/profile ごとに
最大2組を保持します。登録関連は刺激の発生、意味一致、実行成功の証明を兼ねません。

確認には `python tests/viewer_verification_sources.py` を使用します。
