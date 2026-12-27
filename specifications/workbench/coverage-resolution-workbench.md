# 網羅性の残件解消と版比較

`coverage_resolution.py` は SEC-025 の公開済み台帳を読み取り、同一 project / profile /
scope に限定した残件、グループ集計、版差分、再処理プレビューを返します。新規の承認、
除外、再処理の実行、台帳書込みは行いません。

## 統合

`viewer/features/coverage/coverage-resolution.mjs` の
`mountCoverageResolution(host, {api, metricId, binding, openTarget})` を指標詳細から呼び出します。
`api(mode, payload, signal)` はサーバーで検証した現在の scope を使い、以下の関数へ対応させます。
`metricId` は SEC-025 の metric snapshot ID、`binding` は `scope_binding(scope)` の値です。
`openTarget(id, refs)` は既存の対象画面への移動を担当します。移動先不明の ID を勝手に解決しません。

| mode | 関数と入力 |
| --- | --- |
| residual | `residual_page(root, scope, snapshotId, view=..., offset=..., group=...)` |
| groups | `groups(root, scope, snapshotId, group_ids=groupIds, offset=...)` |
| history | `history(root, scope, family=..., axis=...)` |
| compare | `compare(root, scope, oldBinding, oldId, newBinding, newId, offset=...)` |
| preview | `preview(root, scope, snapshotId, ids)` |

`csv_export(root, scope, sid, view=..., group=..., document=...)` は CSV の文字列を逐次返します。
HTTP 配信時は切断時に generator を閉じてください。先頭の scope 行に元分母と条件を含み、
式として解釈される文字列をエスケープします。

## 解釈

- `remaining` は承認も除外もされていない元分母の ID 数です。指標達成、処理、承認、
  除外は独立した状態で、承認と除外の重複を二重に引きません。
- 分母が UNKNOWN / SUPERSEDED の場合、既知メンバー数を全体分母と断定しません。
  PROVISIONAL は暫定値です。入力トークンが異なる場合は再処理プレビューを拒否します。
- グループ集計はグループ間の重複を除いた ID union です。グループ自体の値は重複し得るため、
  加算や率の平均で親集計を作りません。親指定は明示的な所属フィルタです。
- 版差分は保存されたフラグ、状態、参照の差分です。意味の変化や承認の継承を証明しません。
- プレビューは最大200 ID。承認済みと除外済みは実行候補から分けて表示します。
  参照は証跡ポインタであり、実行可能なタスク ID として扱いません。

対象試験は `python -B -m unittest discover -s tests -p test_coverage_resolution.py` です。
