# #362 DFT・Scan・MBIST 組合せ探索

- 対象 docs/49 §9.3。確認時 HEAD `be28f855`、Windows / Python 3.10.9。
- 既存探索の mode entry/exit、scan×clock/reset、MBIST×functional、done×repair、FAIL×復帰の候補を使用。33 の候補行、34 の組合せ候補、35 のページ、09 の明示義務対応を接続する専用 preview を追加。
- 仕様版・snapshot・profile が一致する義務だけを使用。未探索、対象外、未判定、旧版の disposition を区別する。版のない disposition は現行結果として扱わない。
- `python -m unittest discover -s tests/unit -p test_dft_exploration_preview.py -v` は 2 件成功。
- `python -m unittest discover -s tests/unit -p test_dft_contract_exploration.py -v` は 17 件成功。
- 製品 API/UI 接続、全体試験、独立レビューは未実施。候補登録は検証実行や承認を意味しない。
