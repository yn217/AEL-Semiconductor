# #307 38章 §8.3 数値組合せ探索

専用候補 `src/sael/analysis/numeric_exploration_preview.py` は既存の数値候補生成、33〜35登録、決定表行、09義務対応を利用する。入力仕様とモデルの snapshot/profile/version を照合する。表示予算外の行IDは未処理として返す。生成候補の実行・承認は行わない。

## 実行

Windows / Python 3.10.9、基準 HEAD `50d1bc0723cb37ef202b3feb72e7efb30cc4faed`。固定 S1/P/v1、signed 8bit、積和長4、nearest-even、2 lane。

| コマンド | 結果 |
| --- | --- |
| `python -m unittest discover -s tests/unit -p test_numeric_exploration_preview.py -v` | 2件成功。義務対応、予算残、未探索/対象外、異版、tieを確認 |
| `python -m unittest discover -s tests/unit -p test_datapath_numeric_exploration.py` | 46件成功。既存候補生成・登録・数値規則の関連回帰 |

行予算は表示件数の制限。既存生成器の全候補生成コストは制限しない。未知の値・valid・tag・保持・例外を補完しない。実RTL検証、UI接続、独立受入、全回帰は未実施。
