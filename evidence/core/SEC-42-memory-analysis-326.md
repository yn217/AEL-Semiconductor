# #326 メモリ・SRAM 解析規則

- 対象 docs/42 §9.2。確認時 HEAD は `f56b19ab`、Windows / Python 3.10.9。
- `preview_memory` は #325 候補型の検査結果を利用し、ポートと衝突規則を既存 `memory_contract` に接続する。アドレス・mask・bank/row、組合せ、時点、domain、読出しと更新の候補結果を返す。
- write 優先不足は診断として保持する。未対応のポート種別・アドレス関係は推測しない。規則の出力値は Core が認識する語彙に限定される。
- `python -m unittest discover -s tests/unit -p test_memory_analysis_preview.py -v` は 3 件成功。
- `python -m unittest discover -s tests/unit -p test_memory_contract.py -v` は 37 件成功。
- 製品 API・UI への接続、正式 schema の変更、全体試験、独立レビューは未実施。検証実行や承認を示す結果ではない。
