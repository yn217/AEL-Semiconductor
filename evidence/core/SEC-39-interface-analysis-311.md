# #311 39章 §7.2 IP間インターフェース解析

専用 `src/sael/core/interface_analysis_preview.py` は既存の候補レコード変換・方向/幅/bit/domain/契約照合を利用する。89のinstance/port参照に対応するfrontendポート根拠を明示的に渡し、Clauseとendpoint/domainの対応も版固定の明示リンクで与える。名称による推定や承認は行わない。

## 実行

Windows / Python 3.10.9 / pyslang 11.0.0、基準 HEAD `8fe48112dedfc05db23f0aa7743b07a5577100b5`。

| コマンド | 結果 |
| --- | --- |
| `python -m unittest discover -s tests/unit -p test_interface_analysis_preview.py -v` | 3件成功。実frontendポート方向・幅、固定bit対応、91の包含反例 x=4、欠損/異版を確認 |
| `python -m unittest discover -s tests/unit -p test_interface_contract_model.py` | 26件成功。既存候補モデル関連回帰 |

ポートとClauseの対応根拠は呼出側から供給する。実プロジェクトの自動リンク生成、GUI接続、deadlock証明、独立受入は未実施。組合せloopは既存Coreの構造候補としてのみ扱う。
