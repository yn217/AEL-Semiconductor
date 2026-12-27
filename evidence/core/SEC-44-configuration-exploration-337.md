# #337 Parameter・Configuration 組合せ探索

- 対象 docs/44 §9.3。確認時 HEAD `ebe36de2`、Windows / Python 3.10.9。
- 既存 explorer、33 の候補行、35 のページ処理、09 の義務対応を接続する専用 preview を追加。依存・禁止・同一定義異 instance の組合せは 34 向け候補として返す。
- 09 の対応は明示 parameterRefs と現行 snapshot/profile の義務に限定。旧版、他 profile、廃止義務を除外する。未探索、未判定、対象外は既存状態を保持し、登録で検証済みにしない。
- `python -m unittest discover -s tests/unit -p test_configuration_exploration_preview.py -v` は 2 件成功。
- `python -m unittest discover -s tests/unit -p test_configuration_contract_exploration.py -v` は 33 件成功。
- 製品 API/UI 接続、全体試験、独立レビューは未実施。候補登録は検証実行や承認を意味しない。
