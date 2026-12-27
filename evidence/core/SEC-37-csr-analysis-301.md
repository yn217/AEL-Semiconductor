# #301 37章 §8.2 CSR 解析

専用候補 `src/sael/core/csr_analysis_preview.py` は既存 `csr_model` の検査と更新計算を利用する。snapshot/profile の一致を要求し、SW 受理が不明なら更新を確定しない。優先順は呼出側から同一版の承認済み根拠が渡された場合にのみ利用する。RC の観測と clear 時点は別に評価する。

## 実行

Windows / Python 3.10.9、基準 HEAD `62146d7062124b89064101f43da11f03e044da37`。固定16bit register、base 0x1000、offset 0x20、stride 4、index 2。

| コマンド | 結果 |
| --- | --- |
| `python -m unittest discover -s tests/unit -p test_csr_analysis_preview.py -v` | 3件成功。W1C/W1S、byte enable、配列、未指定bit、重複、優先根拠・版、RC時点を確認 |
| `python -m unittest discover -s tests/unit -p test_csr_model.py` | 21件成功。既存規則の関連回帰 |

承認情報の真偽や権限は呼出側の責務。UI接続、正式schema、実設計への適用、独立受入、全回帰は未実施。
