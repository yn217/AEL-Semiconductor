# M2 要求・実装・受入の対応レビュー

`tests/contracts/m2-requirement-trace-candidate.json` は PRD、DEV、受入 ID の対応候補です。
対象は `release_gate.py` の M2 最小範囲です。後続段階の項目は対象外です。

```sh
python m2_trace_map.py
python -m unittest discover -s tests -p test_m2_trace_map.py
```

検査は ID の存在、重複、最小範囲の網羅と対応表のダイジェストを確認します。
参照文書の SHA-256 も検査します。改行は LF に正規化します。文書変更後は対応を再レビューし、確認した文書の指紋を更新してください。
個々の対応の妥当性は未承認です。レビューでは各行の要求、実装タスク、受入条件を原文と照合し、
不足する組合せを追加してください。確定した対応表とそのダイジェストを範囲承認に含めます。
実行証跡と独立レビューは別途必要です。候補表の検査成功はリリース承認を意味しません。
