# SEC-031 仕様書 Mutation Workbench

既存 `spec_mutation.py` の演算子、盲検隔離、採点を再利用する。SEC-030 の承認済みケースを指定し、型付き原文 span を登録する。50演算子は対象種別とフィールドの前提を持つ。該当 span や代替表現がない場合は NOT_APPLICABLE を記録する。

計画 JSON には `draftId`、`caseId`、`operators`、`nodes`、`seed`、`count`、`mode` を指定する。例として原文 `limit 16` の数値は以下のノードで表現する。

```json
{"id":"n1","kind":"boundary","fields":{"value":16},"spans":{"value":{"start":6,"end":8,"text":"16"}}}
```

span は Unicode 文字位置の半開区間。置換系は `replacementValue` と `replacementText`、論理演算子などは `alternatives` を指定する。元テキストとの一致を検査する。2〜4演算子の `chains` で複合候補を生成できる。重複と前提不足は別状態に残す。

計画試算後に再実行して保存し、生成バッチを進める。別担当が原文・派生版・根拠を確認して妥当性と検出可能性を裁定する。構文変更だけで VALID にしない。盲検セットには正解、元版、演算子名を含めず、clean control を混ぜられる。差分レビューでは旧新版だけを出力する。

評価後は SEC-029 の reportId と期待所見・抽出所見の対応を指定して検出結果を独立裁定する。未実行、未確定、部分検出は厳格スコアに加点しない。派生ファイルは明示操作で生成し、原本は変更しない。

図表のバイナリ再描画、SMT による自動等価性証明、外部モデル実行と組織認証は未接続。型付き span と代替表現の正しさは人間の審査が必要。

対象検証は `python -B -m unittest discover -s tests -p test_mutation_workbench.py` と `node --check viewer/services/planner-workbench.mjs`。
