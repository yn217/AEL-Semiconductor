# 決定表のローカル候補レビュー

M2 プレビューの規則を人が原文と照合するためのローカル記録。
正本の Review、RTL の検証実行、仕様承認とは独立している。
正式契約への統合は独立レビューを要する。

## 候補 API

`GET /api/v1/decision-rule-review` は `snapshot`、`rule` と任意の
`draft`（正の候補版番号）を受け取る。規則、原文アンカー、未解決参照、
現行レビュー、入力 digest を返す。

`POST /api/v1/decision-rule-review` はローカルセッション認証と
`X-SAEL-Confirm: yes` を要求する。JSON の必須項目は
`snapshotId`、`previewDigest`、`draftRevision`（元プレビューは0）、
`ruleId`、`revision`（未記録は0）、`decision`（approved または rejected）、
`reviewer`、`reason`。版競合は409。承認には解決済みの規則・期待の根拠が必要。
確認者名はローカル入力であり、本人認証を表さない。

記録は `.sael-workbench/decision-rule-reviews.sqlite` に追記する。
snapshot/profile/表ID/入力digestが一致するレビューだけを評価に使う。
候補版または原文が変われば再レビューする。拒否は期待を定義済みにしない。
プレビューの追加 `reviewDigest` はページ・マトリクス・CSV間の変更検出に使う。
元の仕様、RTL、正本の承認記録は変更しない。
