# RTL 意味レビューのローカル契約

GUI-012 の人間判断を Trace ごとに記録する。対象は現行 profile の解決済み
`implemented_by` Trace と RTL 原文アンカー。instance path は利用者の宣言であり、
elaboration による解決を保証しない。形式検査、実行結果、Trace 承認は独立する。

## API

`POST /api/v1/rtl-semantic-review` は既存のローカル session と明示確認ヘッダーを使用する。
read は operation、snapshotId、profileId、traceId、instance を受け取り、原文参照、
Trace 承認状態、項目別判断を返す。write は operation と judgment を受け取る。
judgment は snapshotId、profileId、traceId、instance、traceDigest、aspect、state、
reason、version、key を必須とする。項目は scope、guard、effect、exception、priority、
timing、width、clock_reset。状態は UNKNOWN、PARTIAL、MISMATCH、MATCH。

書込みには現行版の Trace 承認が必要。version は項目ごとの CAS、key は再送用の
一意キー。異なる内容でのキー再利用と版競合を拒否する。操作者はローカル OS ユーザー。
保存先は `.sael-workbench/rtl-semantic.sqlite3`。原本や Trace を変更しない。
snapshot、profile、Trace digest が変わった判断は STALE として表示し、現行の一致に数えない。
項目判断から要求全体の MATCH や製品合格を自動生成しない。
