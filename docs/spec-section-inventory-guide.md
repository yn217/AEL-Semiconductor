# 節単位のレビュー台帳

`python tools/spec_section_inventory.py` は番号付き仕様文書を節に分割し、行範囲と SHA-256 を出力します。同じ文書番号の別文書もパスで区別します。コードフェンス内の見出しは節に数えません。

レビュー結果は JSON 配列として別ファイルに保存し、`--reviews FILE` で読み込みます。各記録には `sectionId`、`documentDigest`、`sectionDigest`、`state`、`reviewer`、`evidenceRefs` を記載します。状態は `reviewed`、`finding`、`unresolved` です。指摘がある場合は `findingRefs` も必要です。

文書変更後は記録を `stale` とし、再確認を求めます。参照先の内容やレビューの妥当性は担当者が確認します。台帳の生成だけでは REV-01A の完了や承認を示しません。

台帳の文書・節 digest は Git の改行変換に対応するため CRLF を LF に正規化して計算します。製品の原文アンカー用 raw hash とは別の値です。

## 文書間リンクの確認

`python -B tools/audit_spec_links.py` は `docs/` 以下の Markdown のインラインリンクと参照定義について、ローカルの参照先が存在するかを検査します。コードフェンス内は除外し、外部 URL は取得しません。欠落時は終了コード 1 と文書・行・参照先を出力します。

見出しフラグメント、参照定義の使用状況、リンク先の意味や規範の優先関係は別途レビューします。この検査は節レビューの承認状態を変更しません。
