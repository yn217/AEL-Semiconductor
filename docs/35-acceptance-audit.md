# 35 受入証跡の確認

試験実行時は環境、コマンド、開始・終了時刻を記録する。終了時にソース指紋を再計算し、不一致なら非0で終了して証跡を無効とする。指紋にはAPI・DB契約、RTLスコアボード、画像も含む。試験成功は独立した受入承認を意味しない。

`tests/contracts/acceptance-evidence.json` は docs/05 の AT と docs/07 の UIA に対応する試験候補を記録する。参照先の試験は受入条件の一部を検査する場合がある。試験成功だけで受入済みにはしない。

```powershell
python acceptance_audit.py
python acceptance_audit.py --run AT-007 --report .sael-cache/at-007.json
```

既定では参照先とIDの整合だけを確認する。指定IDの試験だけを実行できる。JSONには終了コード、実行時刻、ソースツリーの指紋を記録する。指紋対象はリポジトリの Python、UI、スキーマ、文書、試験、FIFO fixture の対象拡張子のファイルで、生成キャッシュとベンチマーク出力は除外する。

受入判定には操作全体、対象版、実行環境、PR、独立レビューの照合が必要。現在の一覧はすべて未承認。AT-028 は M4、AT-029 は M3 の範囲で、MVP 判定時は段階を明記する。UIA-10 の操作録画と独立レビューの PR 添付は未確認。

1920×1080 の操作画像と録画は `python tests/capture_workbench_evidence.py` で取得する。既定の保存先は `.sael-cache/ui-evidence/mvp`。DEMO FIFO を使用し、テーマ別の画面と操作時刻を記録する。欠落・stale・FAIL の画面は `python tests/capture_workbench_states.py` で隔離した模擬入力から取得する。保存先は `.sael-cache/ui-evidence/status`。実際の EDA 結果と独立レビューは別途必要。

`capture.json` はスナップショット ID、ソースツリー指紋、画像と録画の SHA-256 を記録する。取得中にソースツリーが変わった場合は証跡の確定を中止する。UIA-10 の PR 添付と独立レビューは未実施。

## 内蔵ブラウザでの操作確認

外部ブラウザを起動せずに確認する場合は `python tests/inapp_workbench_server.py --report .sael-cache/ui-evidence/inapp-probe.json` を起動し、表示されたURLをCodexの内蔵ブラウザで開く。仕様選択、RTL候補、Follow、テーマ、固定、パタン併記、SVA切替を実画面のDOM操作で検査する。結果にはviewportとsnapshot IDを記録する。画面画像や独立レビューの証跡は生成しない。

比較ペインの表示幅と独立スクロールも実画面で検査する。受信側は起動時のソース指紋と受信時の指紋、公開snapshot IDを照合し、不一致を成功として記録しない。

版競合の画面確認には `--review-sandbox` を追加する。元fixtureを一時ディレクトリに複製し、複製へのレビュー保存を許可する。画面プローブが旧版を再送し、実際の409応答を画面に渡す。終了時に一時コピーを削除する。通常の起動では書き込みを許可しない。
