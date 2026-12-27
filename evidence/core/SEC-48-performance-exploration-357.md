# #357 性能・帯域・Latency の組合せ探索

- 対象 docs/48 §9.3。確認時 HEAD `b233fe71`、Windows / Python 3.10.9。
- 既存の 10 軸と独立した 55 組の同時組合せ探索を使用。明示されたケースを snapshot/profile/仕様版/instance で照合し、33 の行、34 の組合せ候補、35 のページと 09 の義務対応へ接続。
- 現行義務だけを対応付け、対象外と未探索を分離する。未登録ケース、旧版義務、異なる cursor 版は拒否する。軸の状態から組合せ状態を推測しない。
- `python -m unittest discover -s tests/unit -p test_performance_exploration_preview.py -v` は 2 件成功。
- `python -m unittest discover -s tests/unit -p test_performance_contract_exploration.py -v` は 23 件成功。
- 製品 API/UI 接続、全体試験、独立レビューは未実施。候補登録は検証実行・承認を意味しない。
