# RTL 意味レビューのローカル契約

GUI-012 の人間判断を Trace ごとに記録する。対象は現行 profile の解決済み
`implemented_by` Trace と RTL 原文アンカー。instance path は明示的な
Component の経路検査と照合する。未定義、曖昧、未対応の経路は UNKNOWN とする。
PATH_RESOLVED は named-port と parameter の経路検査結果であり、完全な
elaboration や意味証明を保証しない。形式検査、実行結果、Trace 承認は独立する。

## API

`POST /api/v1/rtl-semantic-review` は既存のローカル session と明示確認ヘッダーを使用する。
read は operation、snapshotId、profileId、traceId、instance を受け取り、原文参照、
Trace 承認状態、項目別判断を返す。write は operation と judgment を受け取る。
judgment は snapshotId、profileId、traceId、instance、traceDigest、aspect、state、
reason、version、key を必須とする。項目は scope、guard、effect、exception、priority、
timing、width、clock_reset。状態は UNKNOWN、PARTIAL、MISMATCH、MATCH。

書込みには現行版の Trace 承認が必要。version は項目ごとの CAS、key は再送用の
一意キー。異なる内容でのキー再利用と版競合を拒否する。操作者はローカル OS ユーザー。
MATCH の記録には PATH_RESOLVED が必要。未解決範囲は UNKNOWN または PARTIAL として残す。
保存先は `.sael-workbench/rtl-semantic.sqlite3`。原本や Trace を変更しない。
snapshot、profile、Trace digest が変わった判断は STALE として表示し、現行の一致に数えない。
項目判断から要求全体の MATCH や製品合格を自動生成しない。

## RTL からの逆引き

同じ API の reverse は operation、snapshotId、profileId、artifactId、module、
offset を受け取る。選択 module の構文上の代入を最大50件ずつ返し、登録済み
Trace の原文範囲との重なりを提示する。重なりは意味一致を示さない。
範囲が重ならない場合も仕様不存在とは判定しない。解析レベルと診断を返し、
関連の探索上限に達した行は省略ありと表示する。
構文索引は snapshot 内の上限付きキャッシュを再利用する。
